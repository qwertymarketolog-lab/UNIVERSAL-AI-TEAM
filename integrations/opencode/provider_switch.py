"""Canonical three-provider switch: UAT-OPENCODE / UAT-ANYMODEL / UAT-BEGET.

This module encodes the explicit, independent provider selections for UAT and
the rules that keep them from being mixed up:

- ``UAT-OPENCODE``  — native OpenCode free models only.
- ``UAT-ANYMODEL``   — AnyModel API, admitted only via the canonical
  ``provider_policy`` zero-price + fresh-catalog + active/inference-verified
  runtime gate. It is an independent provider and is NEVER merged with
  OpenCode Free.
- ``UAT-BEGET``      — Beget AI Gateway; paid execution requires explicit owner
  approval, verified price, sufficient balance and runtime availability.

Relationship to the team profiles (``team_switch``): the provider selection is a
*different* axis from the team complexity profiles (FREE-5 / BEGET-6). This
module is the single place that binds provider selection to teams:

- UAT-OPENCODE → UAT-FREE-5 (free-only)
- UAT-BEGET    → UAT-BEGET-6 (six levels; Auditor stays free Nemotron)
- UAT-ANYMODEL → independent; has no dedicated team profile and is admitted
  per-role through the canonical gate only (never auto-fallback to paid).

Admission is delegated to ``provider_policy`` — this module introduces no
second admission mechanism. There is no provider here; only selection/route.
Nothing in this module performs network I/O or paid inference.
"""
from __future__ import annotations

from typing import Any

try:  # Imported by tests with integrations/opencode on sys.path.
    from provider_policy import (
        ANYMODEL_PROVIDER,
        OPENCODE_PROVIDER,
        evaluate_admission,
    )
    from team_switch import (
        BEGET_PROFILE,
        FREE_PROFILE,
        FREE_AUDITOR,
        SwitchError,
        resolve_profile as resolve_team_profile,
    )
except ImportError:  # Package-style fallback.
    from .provider_policy import (
        ANYMODEL_PROVIDER,
        OPENCODE_PROVIDER,
        evaluate_admission,
    )
    from .team_switch import (
        BEGET_PROFILE,
        FREE_PROFILE,
        FREE_AUDITOR,
        SwitchError,
        resolve_profile as resolve_team_profile,
    )


BEGET_PROVIDER = "beget"

PROVIDER_OPENCODE = "UAT-OPENCODE"
PROVIDER_ANYMODEL = "UAT-ANYMODEL"
PROVIDER_BEGET = "UAT-BEGET"

KNOWN_PROVIDERS: tuple[str, ...] = (
    PROVIDER_OPENCODE,
    PROVIDER_ANYMODEL,
    PROVIDER_BEGET,
)

# Explicit provider → low-level provider id (OpenCode runtime prefix).
PROVIDER_LOW_LEVEL: dict[str, str] = {
    PROVIDER_OPENCODE: OPENCODE_PROVIDER,
    PROVIDER_ANYMODEL: ANYMODEL_PROVIDER,
    PROVIDER_BEGET: BEGET_PROVIDER,
}

# Provider → team profile binding (OpenCode→FREE-5, Beget→BEGET-6).
PROVIDER_TO_TEAM: dict[str, str | None] = {
    PROVIDER_OPENCODE: FREE_PROFILE,
    PROVIDER_ANYMODEL: None,  # independent; no dedicated team profile
    PROVIDER_BEGET: BEGET_PROFILE,
}

COMMAND_ALIASES: dict[str, str] = {
    "/uat-opencode": PROVIDER_OPENCODE,
    "uat-opencode": PROVIDER_OPENCODE,
    "/uat-anymodel": PROVIDER_ANYMODEL,
    "uat-anymodel": PROVIDER_ANYMODEL,
    "/uat-beget": PROVIDER_BEGET,
    "uat-beget": PROVIDER_BEGET,
}


class ProviderSwitchError(ValueError):
    """Raised when an unknown or unsupported provider selection is supplied."""


def resolve_provider(token: Any) -> str:
    """Resolve a provider token/command to a canonical provider name.

    Accepts ``/uat-opencode``, ``uat-opencode``, ``UAT-OPENCODE``
    (case-insensitive) and likewise for anymodel/beget. Everything else raises
    :class:`ProviderSwitchError` — unknown providers are never guessed.
    """
    if not isinstance(token, str) or not token.strip():
        raise ProviderSwitchError("provider selection is required")
    raw = token.strip()
    canonical = COMMAND_ALIASES.get(raw.casefold(), raw.casefold())
    for name in KNOWN_PROVIDERS:
        if canonical.casefold() == name.casefold():
            return name
    # Accept the two existing team-profile names as explicit aliases only.
    try:
        team = resolve_team_profile(raw)
    except SwitchError:
        team = None
    if team == FREE_PROFILE:
        return PROVIDER_OPENCODE
    if team == BEGET_PROFILE:
        return PROVIDER_BEGET
    raise ProviderSwitchError(f"unknown or unsupported provider: {token!r}")


def provider_kind(provider: str) -> str:
    """Return the stable kind string for a provider (derived from its name)."""
    provider = resolve_provider(provider)
    return provider.split("-", 1)[1] if "-" in provider else provider


def low_level_provider(provider: str) -> str:
    """Return the OpenCode runtime provider id for a UAT provider selection."""
    provider = resolve_provider(provider)
    return PROVIDER_LOW_LEVEL[provider]


def team_for_provider(provider: str) -> str | None:
    """Return the bound team profile, or None for the independent AnyModel."""
    provider = resolve_provider(provider)
    return PROVIDER_TO_TEAM[provider]


def is_independent_provider(provider: str) -> bool:
    """True for providers not bound to a FREE-5/BEGET-6 team profile."""
    return team_for_provider(provider) is None


def describe_providers() -> list[dict[str, Any]]:
    """Return a display/registry view of the three independent providers.

    This is the machine-readable source used by UI/CLI listing and by tests to
    assert that AnyModel is registered, distinct and not merged with OpenCode.
    """
    out: list[dict[str, Any]] = []
    for name in KNOWN_PROVIDERS:
        out.append({
            "provider": name,
            "low_level": PROVIDER_LOW_LEVEL[name],
            "team_profile": PROVIDER_TO_TEAM[name],
            "independent": PROVIDER_TO_TEAM[name] is None,
            "auditor": FREE_AUDITOR,
            "paid_default": name == PROVIDER_BEGET,
        })
    return out


def select_provider_route(
    provider: str,
    *,
    task: str,
    routing_config: dict[str, Any] | None = None,
    runtime: dict[str, Any] | None = None,
    anymodel_catalog: Any = None,
    anymodel_catalog_error: str | None = None,
    authorize_paid: bool = False,
) -> dict[str, Any]:
    """Build a PLAN_ONLY provider route for an explicit provider selection.

    This is a thin, canonical wrapper over the existing selection admission. It
    does NOT reimplement routing. For AnyModel it returns the set of role
    candidates that would be admitted by ``provider_policy`` for the active
    runtime — delegating every decision to the single canonical gate.

    Beget paid execution is never authorized here; ``authorize_paid`` only
    signals intent and is always surfaced as PLAN_ONLY.
    """
    provider = resolve_provider(provider)
    if not isinstance(task, str) or not task.strip():
        raise ProviderSwitchError("task description is required")
    policy = routing_config or {}
    role_candidates = policy.get("role_candidates") or {}

    if provider == PROVIDER_BEGET and not authorize_paid:
        # Paid execution requires explicit owner approval; surface denial.
        return {
            "provider": provider,
            "low_level": BEGET_PROVIDER,
            "team_profile": BEGET_PROFILE,
            "status": "PLAN_ONLY",
            "paid_default": True,
            "paid_authorized": False,
            "roles": [],
            "note": "paid_execution_requires_owner_approval",
        }

    if provider != PROVIDER_ANYMODEL:
        # OpenCode (free-only) and Beget map to team profiles; their routes are
        # produced by team_switch.build_switch_route. We only surface the
        # provider binding here (no second router).
        return {
            "provider": provider,
            "low_level": PROVIDER_LOW_LEVEL[provider],
            "team_profile": PROVIDER_TO_TEAM[provider],
            "status": "PLAN_ONLY",
            "paid_default": provider == PROVIDER_BEGET,
            "paid_authorized": provider == PROVIDER_BEGET and authorize_paid,
            "roles": [],
            "note": "delegated_to_team_profile",
        }

    # AnyModel: independent admission via the canonical gate.
    active = None
    if runtime:
        active = set(runtime.keys())
    admitted: list[str] = []
    for role, candidates in role_candidates.items():
        for candidate in candidates:
            if not isinstance(candidate, str) or not candidate.startswith(
                ANYMODEL_PROVIDER + "/"
            ):
                continue
            decision = evaluate_admission(
                candidate,
                policy=policy,
                active_models=active,
                catalog=anymodel_catalog,
                catalog_error=anymodel_catalog_error,
            )
            if decision is not None and decision.allowed:
                admitted.append(candidate)
    return {
        "provider": provider,
        "low_level": ANYMODEL_PROVIDER,
        "team_profile": None,
        "status": "PLAN_ONLY",
        "paid_default": False,
        "paid_authorized": False,
        "admitted_anymodel_models": admitted,
        "automatic_paid_fallback": False,
        "note": "anymodel_independent_zero_price_only",
    }