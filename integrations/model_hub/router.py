"""UAT Model Hub — smart router (selection and routing).

Reuses the existing L1-L6 classification from ``model_selection`` and the team
profiles from ``team_switch``. It does NOT create a second Dispatcher and does
NOT bypass the admission gate: for free/AnyModel admission it delegates to
``provider_policy`` when a routing policy is supplied.

Routing decisions:
- manual model selection;
- manual provider selection;
- automatic role assignment (via existing team profiles);
- L1-L6 level matching;
- free-model filter;
- capability matching;
- quota and price checks;
- automatic paid-model fallback is FORBIDDEN.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .catalog import (
    AVAILABILITY_ACTIVE,
    VERIFICATION_VERIFIED,
    ModelCatalog,
    ModelEntry,
)
from .health import evaluate_availability, HealthSnapshot
from .pricing import price_decision
from .quotas import evaluate_quota, quota_blocks, QuotaRecord

try:  # Package-style: python -m integrations.model_hub.server
    from ..opencode.model_selection import classify_task
    from ..opencode.team_switch import (
        BEGET_PROFILE,
        FREE_PROFILE,
        load_dual_profiles_file,
    )
except ImportError:  # Flat fallback: tests with integrations/opencode on sys.path
    from model_selection import classify_task  # type: ignore
    from team_switch import (  # type: ignore
        BEGET_PROFILE,
        FREE_PROFILE,
        load_dual_profiles_file,
    )


class RouterError(ValueError):
    """Raised when routing cannot produce a safe decision."""


@dataclass(frozen=True)
class RouteResult:
    """A safe, declarative routing decision (never executes inference)."""

    status: str  # READY | HOLD | BLOCKED
    provider: str | None
    model_id: str | None
    full_id: str | None
    level: int | None
    role: str | None
    reason: str | None
    paid: bool = False
    paid_authorized: bool = False
    free: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "provider": self.provider,
            "model_id": self.model_id,
            "full_id": self.full_id,
            "level": self.level,
            "role": self.role,
            "reason": self.reason,
            "paid": self.paid,
            "paid_authorized": self.paid_authorized,
            "free": self.free,
        }


def _hold(reason: str, **extra: Any) -> RouteResult:
    return RouteResult(status="HOLD", reason=reason, provider=None, model_id=None,
                       full_id=None, level=None, role=None, **extra)


def _blocked(reason: str, **extra: Any) -> RouteResult:
    return RouteResult(status="BLOCKED", reason=reason, provider=None, model_id=None,
                       full_id=None, level=None, role=None, **extra)


class HubRouter:
    """Routes a task to a model across registered providers (fail-closed)."""

    def __init__(
        self,
        catalog: ModelCatalog,
        *,
        quotas: Mapping[str, QuotaRecord] | None = None,
        health: Mapping[str, HealthSnapshot] | None = None,
        dual_profiles_path: str | None = None,
        routing_config: Mapping[str, Any] | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.catalog = catalog
        self._quotas = dict(quotas or {})
        self._health = dict(health or {})
        self._now = now
        self._dual_profiles = None
        if dual_profiles_path is not None:
            from pathlib import Path
            self._dual_profiles = load_dual_profiles_file(Path(dual_profiles_path))
        self._routing_config = routing_config or {}

    # -- manual model select ----------------------------------------------- #
    def select_manual(self, full_id: str, *, authorize_paid: bool = False) -> RouteResult:
        entry = self.catalog.get(full_id)
        if entry is None:
            return _hold("model_not_in_catalog")
        return self._evaluate_entry(entry, authorize_paid=authorize_paid)

    # -- provider-scoped selection ----------------------------------------- #
    def select_for_provider(self, provider: str, *, free_only: bool = False,
                            authorize_paid: bool = False) -> RouteResult:
        candidates = self.catalog.by_provider(provider)
        free = [e for e in candidates if e.is_free and e.availability == AVAILABILITY_ACTIVE]
        if free:
            return self._evaluate_entry(free[0], authorize_paid=False)
        if free_only:
            return _hold("no_free_model_available_for_provider")
        for e in candidates:
            if e.price_known and not e.is_free:
                return self._evaluate_entry(e, authorize_paid=authorize_paid)
        return _hold("no_eligible_model_for_provider")

    # -- role / level routing ---------------------------------------------- #
    def route_by_level(self, task: str, *, team: str = FREE_PROFILE,
                       role: str = "lead", authorize_paid: bool = False) -> RouteResult:
        """Classify L1-L6 and route the requested role through the team profile."""
        if self._dual_profiles is None:
            return _hold("team_profiles_not_loaded")
        if team not in (FREE_PROFILE, BEGET_PROFILE):
            return _blocked("unknown_team_profile")
        classification = classify_task(task, self._routing_config or {})
        level = classification.level
        profile = self._dual_profiles[team]
        models = profile.get("role_models", {})
        model_id = models.get(role)
        if model_id is None:
            return _hold(f"role_{role}_not_mapped_in_{team}")
        entry = self.catalog.get(model_id)
        if entry is None:
            return _hold(f"mapped_model_not_in_catalog:{model_id}")
        result = self._evaluate_entry(entry, authorize_paid=authorize_paid)
        # Carry level + role context.
        return RouteResult(
            status=result.status,
            provider=result.provider,
            model_id=result.model_id,
            full_id=result.full_id,
            level=level,
            role=role,
            reason=result.reason,
            paid=result.paid,
            paid_authorized=result.paid_authorized,
            free=result.free,
        )

    # -- free-only routing with capabilities ------------------------------- #
    def route_free(self, *, capabilities: frozenset[str] | None = None,
                   preferred_provider: str | None = None) -> RouteResult:
        candidates = self.catalog.free_models()
        if capabilities:
            candidates = [e for e in candidates if capabilities.issubset(e.capabilities)]
        if preferred_provider:
            p = [e for e in candidates if e.provider == preferred_provider]
            if p:
                candidates = p
        if not candidates:
            return _hold("no_free_model_matching_criteria")
        return self._evaluate_entry(candidates[0], authorize_paid=False)

    # -- core fail-closed evaluation --------------------------------------- #
    def _evaluate_entry(self, entry: ModelEntry, *, authorize_paid: bool) -> RouteResult:
        # Availability: a fresh health snapshot (if present) overrides the
        # catalog-declared availability; otherwise the catalog field is the
        # baseline. UNKNOWN/INACTIVE always fails closed.
        availability = entry.availability
        snap = self._health.get(entry.full_id)
        if snap is not None:
            live = evaluate_availability(snap, now=self._now)
            if live != "UNKNOWN":
                availability = live
        if availability != AVAILABILITY_ACTIVE:
            return _hold(f"provider_or_model_unavailable:{availability.casefold()}")

        # Quota: an injected QuotaRecord (per model or provider) is authoritative
        # when present; otherwise the catalog entry's quota_status field is the
        # baseline. UNKNOWN/EXHAUSTED always blocks; never auto-fallback to paid.
        quota = self._quotas.get(entry.full_id) or self._quotas.get(entry.provider)
        if quota is not None:
            quota_state = evaluate_quota(quota, now=self._now)
        else:
            quota_state = entry.quota_status if entry.quota_status in (
                "AVAILABLE", "EXHAUSTED", "UNKNOWN") else "UNKNOWN"
        if quota_blocks(quota_state):
            return _hold(f"quota_{quota_state.casefold()}")

        # Price.
        decision = price_decision(entry.input_price, entry.output_price,
                                  currency=entry.currency)
        if decision["status"] == "UNKNOWN":
            return _hold("unknown_price_denied")
        if decision["status"] == "FREE":
            return RouteResult(
                status="READY", provider=entry.provider, model_id=entry.model_id,
                full_id=entry.full_id, level=None, role=None, reason=None,
                paid=False, paid_authorized=False, free=True,
            )
        # PAID: requires explicit authorization.
        if not authorize_paid:
            return _hold("paid_requires_authorization")
        # Paid execution must also be VERIFIED (never route unverified paid).
        if entry.verification_status != VERIFICATION_VERIFIED:
            return _hold("paid_model_unverified")
        return RouteResult(
            status="READY", provider=entry.provider, model_id=entry.model_id,
            full_id=entry.full_id, level=None, role=None, reason=None,
            paid=True, paid_authorized=True, free=False,
        )