"""Declarative team profiles, route annotation, fallback and budget helpers.

This module is intentionally pure and side-effect free: it performs no file or
network I/O, does not call providers or OpenCode, and does not execute any
model. All functions operate only on caller-supplied configuration, task text
and runtime metadata.

Safety boundary:
- The six complexity levels (from ``model_selection.py``) remain independent
  from the six team profiles declared in ``config/model-routing.json``.
- ``beget/*`` profile models are declarations only and are never authorized
  for execution or fallback, regardless of runtime metadata or config flags.
- Routes and fallback decisions are always PLAN_ONLY.
- Budget and fallback records are declarative audit structures. Runtime
  enforcement is NOT wired and does NOT exist yet.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

try:  # Imported by tests with integrations/opencode on sys.path.
    from model_selection import classify_task, roles_for_level
except ImportError:  # Package-style import fallback.
    from .model_selection import classify_task, roles_for_level


PROFILE_NAMES: tuple[str, ...] = (
    "FREE",
    "ECONOMY",
    "ARCHITECT",
    "DEVELOPER",
    "QA",
    "PREMIUM",
)

PROFILE_ROLES: tuple[str, ...] = (
    "lead",
    "architect",
    "coder",
    "qa",
    "auditor",
    "designer",
    "build",
)

# Only explicitly listed transient failures may be considered for fallback.
PERMITTED_FALLBACK_REASONS: frozenset[str] = frozenset({
    "rate_limited",
    "rate_limit",
    "timeout",
    "temporary_unavailable",
    "transient_error",
    "service_unavailable",
    "overloaded",
})

DECLARATIVE_ENFORCEMENT_STATUS = "DECLARATIVE_ONLY_NOT_RUNTIME_ENFORCED"


class ProfilingError(ValueError):
    """Raised when team profile configuration or inputs are invalid."""


def _validate_profile_mapping(profile_name: str, raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise ProfilingError(f"team profile {profile_name!r} must be a mapping")
    keys = set(raw.keys())
    expected = set(PROFILE_ROLES)
    missing = expected - keys
    extra = keys - expected
    if missing:
        raise ProfilingError(
            f"team profile {profile_name!r} missing roles: {sorted(map(str, missing))}"
        )
    if extra:
        raise ProfilingError(
            f"team profile {profile_name!r} has unknown roles: {sorted(map(str, extra))}"
        )

    validated: dict[str, str] = {}
    for role in PROFILE_ROLES:
        value = raw[role]
        if not isinstance(value, str):
            raise ProfilingError(
                f"team profile {profile_name!r} role {role!r} model must be a string"
            )
        if not value or value != value.strip():
            raise ProfilingError(
                f"team profile {profile_name!r} role {role!r} model must be non-empty without surrounding whitespace"
            )
        if "/" not in value:
            raise ProfilingError(
                f"team profile {profile_name!r} role {role!r} model must be provider/model"
            )
        provider, model = value.split("/", 1)
        if not provider.strip() or not model.strip():
            raise ProfilingError(
                f"team profile {profile_name!r} role {role!r} model must have non-empty provider and model"
            )
        validated[role] = value
    return validated


def validate_profiles(config: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """Validate and return a detached copy of the six team profiles.

    Requires exactly the six known profile names, exactly the seven profile
    roles in each profile, and non-empty ``provider/model`` strings.
    """
    if not isinstance(config, Mapping):
        raise ProfilingError("config must be a mapping")
    profiles = config.get("team_profiles")
    if not isinstance(profiles, Mapping):
        raise ProfilingError("config must contain a team_profiles mapping")

    keys = set(profiles.keys())
    expected = set(PROFILE_NAMES)
    missing = expected - keys
    extra = keys - expected
    if missing:
        raise ProfilingError(
            f"missing team profiles: {sorted(map(str, missing))}"
        )
    if extra:
        raise ProfilingError(
            f"unknown team profiles: {sorted(map(str, extra))}"
        )

    validated: dict[str, dict[str, str]] = {}
    for name in PROFILE_NAMES:
        validated[name] = _validate_profile_mapping(name, profiles[name])
    return validated


def select_profile(
    name: str,
    config: Mapping[str, Any],
) -> Mapping[str, str]:
    """Return an immutable view of a validated profile's role -> model map."""
    if not isinstance(name, str) or name not in PROFILE_NAMES:
        raise ProfilingError(f"unknown team profile: {name!r}")
    profiles = validate_profiles(config)
    return MappingProxyType(dict(profiles[name]))


def profile_models(
    profile: str | Mapping[str, str],
    config: Mapping[str, Any],
) -> tuple[str, ...]:
    """Return the profile model IDs in canonical role order.

    ``profile`` may be a profile name or a profile mapping (for example the
    result of :func:`select_profile`).
    """
    if isinstance(profile, str):
        selected = select_profile(profile, config)
    elif isinstance(profile, Mapping):
        selected = MappingProxyType(_validate_profile_mapping("<profile>", profile))
    else:
        raise ProfilingError("profile must be a profile name or mapping")
    return tuple(selected[role] for role in PROFILE_ROLES)


def _runtime_fields(entry: Any) -> tuple[bool, Any] | None:
    if entry is None:
        return None
    if isinstance(entry, Mapping):
        return bool(entry.get("active", False)), entry.get("pricing_status")
    return (
        bool(getattr(entry, "active", False)),
        getattr(entry, "pricing_status", None),
    )


def classify_pricing_status(
    model_id: str,
    runtime: Mapping[str, Any] | None,
) -> str:
    """Classify a declared profile model for PLAN_ONLY annotation.

    Only ``opencode/*-free`` models confirmed by the caller-supplied runtime
    as active with ``pricing_status == "verified_free"`` become
    ``"verified_free"``. ``beget/*`` is always declared paid and unauthorized.
    """
    if not isinstance(model_id, str) or "/" not in model_id:
        return "denied_invalid_model_id"
    provider, model = model_id.split("/", 1)
    provider_cf = provider.strip().casefold()
    model_cf = model.strip().casefold()
    if not provider_cf or not model_cf:
        return "denied_invalid_model_id"
    if provider_cf == "beget":
        return "paid_declared_not_authorized"
    if provider_cf != "opencode" or not model_cf.endswith("-free"):
        return "denied_not_verified_free"

    entry = runtime.get(model_id) if isinstance(runtime, Mapping) else None
    fields = _runtime_fields(entry)
    if fields is None:
        return "denied_runtime_unknown"
    active, pricing_status = fields
    if pricing_status == "unknown":
        return "denied_pricing_unknown"
    if not active:
        return "denied_inactive"
    if pricing_status == "verified_free":
        return "verified_free"
    return "denied_pricing_not_verified_free"


def _assert_free_profile_no_paid(profile_name: str, profile: Mapping[str, str]) -> None:
    if profile_name != "FREE":
        return
    for role, model_id in profile.items():
        provider = model_id.split("/", 1)[0].strip().casefold()
        if provider == "beget":
            raise ProfilingError(
                f"FREE profile role {role!r} cannot declare paid provider model"
            )


def build_profile_route(
    name: str,
    task: str,
    config: Mapping[str, Any],
    runtime: Mapping[str, Any] | None,
    *,
    critical_flags: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    """Build a PLAN_ONLY route annotated with declared profile models.

    The six-level classification and level role list are reused unchanged from
    ``model_selection.py``. Each level role is annotated with the selected
    profile's declared model and a pricing classification. Execution is never
    authorized; paid models are never selectable.
    """
    profile = select_profile(name, config)
    _assert_free_profile_no_paid(name, profile)
    flags = dict(critical_flags or {})
    classification = classify_task(task, config, **flags)
    level_roles = roles_for_level(classification.level, config)

    assignments: list[dict[str, Any]] = []
    unmapped_roles: list[str] = []
    for role in level_roles:
        if role not in profile:
            unmapped_roles.append(role)
            assignments.append({
                "role": role,
                "model_id": None,
                "provider": None,
                "model": None,
                "pricing_status": "unmapped_role_not_authorized",
                "execution_status": "PLAN_ONLY",
                "execution_authorized": False,
            })
            continue
        model_id = profile[role]
        provider, model = model_id.split("/", 1)
        pricing_status = classify_pricing_status(model_id, runtime)
        assignments.append({
            "role": role,
            "model_id": model_id,
            "provider": provider,
            "model": model,
            "pricing_status": pricing_status,
            "execution_status": "PLAN_ONLY",
            "execution_authorized": False,
        })

    return {
        "profile": name,
        "level": classification.level,
        "level_name": classification.name,
        "classification_reasons": list(classification.reasons),
        "roles": assignments,
        "unmapped_roles": unmapped_roles,
        "execution_mode": "PLAN_ONLY",
        "execution_status": "PLAN_ONLY",
        "execution_authorized": False,
        "paid_inference_authorized": False,
        "paid_models_enabled": False,
        "automatic_paid_fallback": False,
        "budget_and_fallback_enforcement": DECLARATIVE_ENFORCEMENT_STATUS,
    }


@dataclass(frozen=True)
class BudgetLimits:
    """Declarative budget limit structure (no currency, no persistence)."""

    per_call_limit: float | None = None
    per_task_limit: float | None = None
    per_team_limit: float | None = None
    warn_threshold_ratio: float = 0.7
    stop_threshold_ratio: float = 1.0


@dataclass(frozen=True)
class AttemptRecord:
    """Declarative audit snapshot of one model attempt."""

    attempt_id: str
    role: str
    provider: str | None
    model: str | None
    timestamp: str | None = None
    result: str | None = None
    actual_cost: float | None = None
    fallback_reason: str | None = None


@dataclass(frozen=True)
class FallbackRecord:
    """Declarative audit snapshot of a fallback decision.

    ``attempt_id`` preserves the original failed attempt identifier.
    ``provider``/``model`` describe the fallback target only when allowed.
    """

    attempt_id: str
    original_attempt_id: str
    fallback_attempt_id: str | None
    role: str
    provider: str | None
    model: str | None
    original_model: str
    fallback_reason: str
    timestamp: str | None = None
    result: str | None = None
    actual_cost: float | None = None
    execution_authorized: bool = False
    paid_inference_authorized: bool = False


@dataclass(frozen=True)
class BudgetDecision:
    """Pure arithmetic budget evaluation result."""

    within_budget: bool
    status: str
    ratio: float | None
    actual_cost: float | None
    limit: float | None
    scope: str
    reason: str
    enforced: bool = False


def budget_limits_from_config(config: Mapping[str, Any]) -> BudgetLimits:
    """Read declarative BudgetLimits from config without enforcing anything."""
    raw = config.get("budget") if isinstance(config, Mapping) else None
    if not isinstance(raw, Mapping):
        return BudgetLimits()
    return BudgetLimits(
        per_call_limit=raw.get("per_call_limit"),
        per_task_limit=raw.get("per_task_limit"),
        per_team_limit=raw.get("per_team_limit"),
        warn_threshold_ratio=raw.get("warn_threshold_ratio", 0.7),
        stop_threshold_ratio=raw.get("stop_threshold_ratio", 1.0),
    )


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _coerce_limits(limits: BudgetLimits | Mapping[str, Any]) -> BudgetLimits:
    if isinstance(limits, BudgetLimits):
        return limits
    if isinstance(limits, Mapping):
        return BudgetLimits(
            per_call_limit=limits.get("per_call_limit"),
            per_task_limit=limits.get("per_task_limit"),
            per_team_limit=limits.get("per_team_limit"),
            warn_threshold_ratio=limits.get("warn_threshold_ratio", 0.7),
            stop_threshold_ratio=limits.get("stop_threshold_ratio", 1.0),
        )
    raise ProfilingError("limits must be BudgetLimits or a mapping")


def evaluate_budget(
    actual_cost: Any,
    limits: BudgetLimits | Mapping[str, Any],
    *,
    scope: str = "call",
    accumulated_cost: float = 0.0,
) -> BudgetDecision:
    """Evaluate declarative budget arithmetic only.

    This is a pure function: it does not read prices, persist data, or enforce
    runtime limits. Unknown/non-numeric costs or unset limits block the
    decision (fail-closed), but enforcement itself is NOT wired.
    """
    if scope not in {"call", "task", "team"}:
        raise ProfilingError("scope must be 'call', 'task' or 'team'")
    parsed = _coerce_limits(limits)

    if actual_cost is None or not _is_number(actual_cost):
        return BudgetDecision(
            within_budget=False,
            status="UNKNOWN_PRICE_BLOCKED",
            ratio=None,
            actual_cost=None,
            limit=None,
            scope=scope,
            reason="actual_cost is unknown or non-numeric",
            enforced=False,
        )
    cost = float(actual_cost)
    if cost < 0:
        return BudgetDecision(
            within_budget=False,
            status="INVALID_COST_BLOCKED",
            ratio=None,
            actual_cost=cost,
            limit=None,
            scope=scope,
            reason="actual_cost must be non-negative",
            enforced=False,
        )
    if not _is_number(accumulated_cost) or float(accumulated_cost) < 0:
        return BudgetDecision(
            within_budget=False,
            status="INVALID_ACCUMULATED_COST_BLOCKED",
            ratio=None,
            actual_cost=cost,
            limit=None,
            scope=scope,
            reason="accumulated_cost must be a non-negative number",
            enforced=False,
        )

    limit_value = {
        "call": parsed.per_call_limit,
        "task": parsed.per_task_limit,
        "team": parsed.per_team_limit,
    }[scope]
    if limit_value is None:
        return BudgetDecision(
            within_budget=False,
            status="LIMIT_UNSET_BLOCKED",
            ratio=None,
            actual_cost=cost,
            limit=None,
            scope=scope,
            reason=f"per_{scope}_limit is not explicitly supplied",
            enforced=False,
        )
    if not _is_number(limit_value) or float(limit_value) <= 0:
        return BudgetDecision(
            within_budget=False,
            status="INVALID_LIMIT_BLOCKED",
            ratio=None,
            actual_cost=cost,
            limit=None,
            scope=scope,
            reason="limit must be a positive number",
            enforced=False,
        )
    if not _is_number(parsed.stop_threshold_ratio) or float(parsed.stop_threshold_ratio) <= 0:
        return BudgetDecision(
            within_budget=False,
            status="INVALID_THRESHOLD_BLOCKED",
            ratio=None,
            actual_cost=cost,
            limit=float(limit_value),
            scope=scope,
            reason="stop_threshold_ratio must be positive",
            enforced=False,
        )
    if not _is_number(parsed.warn_threshold_ratio):
        return BudgetDecision(
            within_budget=False,
            status="INVALID_THRESHOLD_BLOCKED",
            ratio=None,
            actual_cost=cost,
            limit=float(limit_value),
            scope=scope,
            reason="warn_threshold_ratio must be numeric",
            enforced=False,
        )

    limit = float(limit_value)
    total = float(accumulated_cost) + cost
    ratio = total / limit
    warn = float(parsed.warn_threshold_ratio)
    stop = float(parsed.stop_threshold_ratio)
    if ratio >= stop:
        status = "STOP_THRESHOLD_REACHED"
        reason = "spend reached or exceeded stop threshold"
        within = False
    elif ratio >= warn:
        status = "WARN_THRESHOLD_REACHED"
        reason = "spend reached warn threshold but is below stop threshold"
        within = True
    else:
        status = "WITHIN_BUDGET"
        reason = "spend is below warn threshold"
        within = True
    return BudgetDecision(
        within_budget=within,
        status=status,
        ratio=ratio,
        actual_cost=cost,
        limit=limit,
        scope=scope,
        reason=reason,
        enforced=False,
    )


def is_within_budget(
    actual_cost: Any,
    limits: BudgetLimits | Mapping[str, Any],
    *,
    scope: str = "call",
    accumulated_cost: float = 0.0,
) -> bool:
    """Return pure arithmetic budget eligibility; unknown price/limit blocks."""
    return evaluate_budget(
        actual_cost,
        limits,
        scope=scope,
        accumulated_cost=accumulated_cost,
    ).within_budget


def _normalize_fallback_reason(error: Any) -> str:
    if not isinstance(error, str):
        return ""
    return error.strip().casefold().replace(" ", "_").replace("-", "_")


def is_permitted_fallback_reason(error: Any) -> bool:
    """Return True only for declared transient fallback reasons."""
    return _normalize_fallback_reason(error) in PERMITTED_FALLBACK_REASONS


def plan_fallback(
    profile_name: str,
    failed_role: str,
    error: Any,
    config: Mapping[str, Any],
    runtime: Mapping[str, Any] | None,
    original_attempt_id: str,
    *,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Plan (never execute) a same-profile verified-free fallback.

    Returns a declarative decision preserving the original attempt in
    ``attempt_id``, ``original_attempt_id`` and ``history``. Paid models are
    never selected, even if runtime metadata claims they are free. There is no
    runtime fallback enforcement wired.
    """
    if not isinstance(original_attempt_id, str) or not original_attempt_id.strip():
        raise ProfilingError("original_attempt_id must be a non-empty string")
    if not isinstance(failed_role, str) or failed_role not in PROFILE_ROLES:
        raise ProfilingError(f"unknown profile role: {failed_role!r}")

    profile = select_profile(profile_name, config)
    _assert_free_profile_no_paid(profile_name, profile)
    original_model = profile[failed_role]
    original_provider = original_model.split("/", 1)[0]
    reason = _normalize_fallback_reason(error)
    permitted = reason in PERMITTED_FALLBACK_REASONS
    history: list[dict[str, Any]] = [{
        "attempt_id": original_attempt_id,
        "role": failed_role,
        "provider": original_provider,
        "model": original_model,
        "result": "FAILED",
        "fallback_reason": reason or "invalid_fallback_reason",
        "timestamp": timestamp,
    }]

    fallback_model: str | None = None
    fallback_provider: str | None = None
    fallback_source_role: str | None = None
    if permitted:
        for role in PROFILE_ROLES:
            candidate = profile[role]
            if candidate == original_model:
                continue
            if classify_pricing_status(candidate, runtime) == "verified_free":
                fallback_model = candidate
                fallback_provider = candidate.split("/", 1)[0]
                fallback_source_role = role
                break

    allowed = fallback_model is not None
    if not permitted:
        decision_status = "FALLBACK_DENIED_NON_TRANSIENT_ERROR"
    elif not allowed:
        decision_status = "FALLBACK_DENIED_NO_SAME_PROFILE_FREE_MODEL"
    else:
        decision_status = "PLAN_ONLY"

    fallback_attempt_id = (
        f"{original_attempt_id}:fallback" if allowed else None
    )
    fallback_pricing_status = "verified_free" if allowed else None
    if allowed and fallback_model is not None:
        history.append({
            "attempt_id": fallback_attempt_id,
            "role": failed_role,
            "source_profile_role": fallback_source_role,
            "provider": fallback_provider,
            "model": fallback_model,
            "pricing_status": fallback_pricing_status,
            "result": "PLAN_ONLY",
            "fallback_reason": reason,
            "timestamp": timestamp,
        })

    record = FallbackRecord(
        attempt_id=original_attempt_id,
        original_attempt_id=original_attempt_id,
        fallback_attempt_id=fallback_attempt_id,
        role=failed_role,
        provider=fallback_provider,
        model=fallback_model,
        original_model=original_model,
        fallback_reason=reason or "invalid_fallback_reason",
        timestamp=timestamp,
        result="PLAN_ONLY" if allowed else "FALLBACK_DENIED",
        actual_cost=None,
        execution_authorized=False,
        paid_inference_authorized=False,
    )

    return {
        "allowed": allowed,
        "status": decision_status,
        "profile": profile_name,
        "role": failed_role,
        "attempt_id": original_attempt_id,
        "original_attempt_id": original_attempt_id,
        "fallback_attempt_id": fallback_attempt_id,
        "original_model": original_model,
        "original_provider": original_provider,
        "fallback_model": fallback_model,
        "fallback_provider": fallback_provider,
        "model": fallback_model,
        "provider": fallback_provider,
        "pricing_status": fallback_pricing_status,
        "fallback_reason": reason or "invalid_fallback_reason",
        "history": history,
        "record": record,
        "execution_status": "PLAN_ONLY",
        "execution_authorized": False,
        "paid_inference_authorized": False,
        "fallback_enforcement": DECLARATIVE_ENFORCEMENT_STATUS,
    }
