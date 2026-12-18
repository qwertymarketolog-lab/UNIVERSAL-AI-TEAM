"""Dual AI team profiles: UAT-FREE-5 (free-only) and UAT-BEGET-6 (Beget paid).

This module is deliberately pure and side-effect free: it performs no file or
network I/O, does not call OpenCode or any provider, and never executes a
model. It provides the switchable *planning* layer for the two teams and reuses
the single canonical admission gate from ``provider_policy.py`` and the six-level
classification from ``model_selection.py`` — it does NOT create a second router.

Conformance guarantees (enforced here and covered by tests):

1. UAT-FREE-5 can never select or plan a ``beget/*`` model.
2. UAT-FREE-5 can never select a paid AnyModel model; AnyModel is admitted only
   through the canonical zero-price + active-catalog gate.
3. UAT-BEGET-6 never silently falls back to a free-only model (except the
   Auditor, which is free by policy).
4. The Auditor role is always free in both profiles (free Nemotron).
5. A paid (beget) task requires an explicit ``authorize_paid=True`` flag.
6. Unknown provider, unknown price, unknown availability or insufficient
   balance all deny execution (fail-closed, no retry).
7. The BEGET profile's paid_models_enabled flag is enforced; a disabled profile
   cannot produce an allowed paid route even when the caller approves it.
7. UAT-FREE-5 (levels 1-5) and UAT-BEGET-6 (levels 1-6) have independent level
   definitions stored separately; editing one does not affect the other.
8. Switching profiles returns independent route objects and never mutates the
   other profile's configuration.

Everything produced here is PLAN_ONLY. Paid inference is never authorized by
this module; actual inference remains a separate, approval-gated concern.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

try:  # Imported by tests with integrations/opencode on sys.path.
    from provider_policy import (
        ANYMODEL_PROVIDER,
        OPENCODE_PROVIDER,
        evaluate_admission,
        split_model_id,
    )
    from model_selection import ModelRuntime, classify_task
except ImportError:  # Package-style import fallback.
    from .provider_policy import (
        ANYMODEL_PROVIDER,
        OPENCODE_PROVIDER,
        evaluate_admission,
        split_model_id,
    )
    from .model_selection import ModelRuntime, classify_task


FREE_PROFILE = "UAT-FREE-5"
BEGET_PROFILE = "UAT-BEGET-6"
PROFILE_NAMES: tuple[str, ...] = (FREE_PROFILE, BEGET_PROFILE)

FREE_AUDITOR = "opencode/nemotron-3.5-lightning-free"

# Only these two command tokens (and their canonical names) map to profiles.
COMMAND_ALIASES: dict[str, str] = {
    "/uat-free": FREE_PROFILE,
    "uat-free": FREE_PROFILE,
    "/uat-beget": BEGET_PROFILE,
    "uat-beget": BEGET_PROFILE,
}

DECLARATIVE_STATUS = "DECLARATIVE_ONLY_NOT_RUNTIME_ENFORCED"


class SwitchError(ValueError):
    """Raised when a dual-team profile or its inputs are invalid."""


# --------------------------------------------------------------------------- #
# Profile resolution and validation
# --------------------------------------------------------------------------- #

def resolve_profile(token: Any) -> str:
    """Resolve a command token or name to a canonical profile name.

    Accepts ``/uat-free``, ``uat-free``, ``UAT-FREE-5`` (case-insensitive),
    likewise for beget. Anything else raises :class:`SwitchError`.
    """
    if not isinstance(token, str) or not token.strip():
        raise SwitchError("profile token is required")
    raw = token.strip()
    canonical = COMMAND_ALIASES.get(raw.casefold(), raw.casefold())
    for name in PROFILE_NAMES:
        if canonical.casefold() == name.casefold():
            return name
    raise SwitchError(f"unknown team profile token: {token!r}")


def _require_mapping(value: Any, what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SwitchError(f"{what} must be a JSON object/mapping")
    return value


def _validated_profile(name: str, raw: Any) -> dict[str, Any]:
    data = _require_mapping(raw, f"profile {name!r}")
    required = {
        "kind", "max_level", "beget_allowed", "paid_models_enabled",
        "automatic_paid_fallback", "auditor", "auditor_policy",
        "levels", "role_models",
    }
    missing = required - set(data.keys())
    if missing:
        raise SwitchError(
            f"profile {name!r} missing fields: {sorted(missing)}"
        )
    kind = data["kind"]
    if isinstance(kind, bool) or not isinstance(kind, str):
        raise SwitchError(f"profile {name!r} kind must be a string")
    max_level = data["max_level"]
    if isinstance(max_level, bool) or not isinstance(max_level, int):
        raise SwitchError(f"profile {name!r} max_level must be an int")
    if max_level not in (5, 6):
        raise SwitchError(f"profile {name!r} max_level must be 5 or 6")
    if name == FREE_PROFILE and kind.casefold() != "free":
        raise SwitchError(f"profile {name!r} kind must be FREE")
    if name == BEGET_PROFILE and kind.casefold() != "beget":
        raise SwitchError(f"profile {name!r} kind must be BEGET")

    levels = _require_mapping(data["levels"], f"profile {name!r} levels")
    parsed_levels: dict[str, list[str]] = {}
    for level_key, roles in levels.items():
        if str(int(level_key)) != str(level_key):
            raise SwitchError(f"profile {name!r} has non-integer level key")
        if not isinstance(roles, list) or not roles or not all(
            isinstance(r, str) and r.strip() for r in roles
        ):
            raise SwitchError(f"profile {name!r} level {level_key} roles invalid")
        parsed_levels[str(int(level_key))] = [r.strip() for r in roles]
    expected_level_keys = {str(n) for n in range(1, max_level + 1)}
    if set(parsed_levels.keys()) != expected_level_keys:
        raise SwitchError(
            f"profile {name!r} must define levels 1..{max_level}"
        )

    role_models = _require_mapping(data["role_models"], f"profile {name!r} role_models")
    parsed_models: dict[str, str] = {}
    for role, model in role_models.items():
        if not isinstance(role, str) or not role.strip():
            raise SwitchError(f"profile {name!r} has empty role name")
        if not isinstance(model, str) or "/" not in model:
            raise SwitchError(
                f"profile {name!r} role {role!r} model must be provider/model"
            )
        parsed_models[role.strip()] = model.strip()

    auditor = data["auditor"]
    if not isinstance(auditor, str) or "/" not in auditor:
        raise SwitchError(f"profile {name!r} auditor must be provider/model")

    # Deep copy so callers can never mutate the source profiles.
    result = copy.deepcopy(dict(data))
    result["levels"] = parsed_levels
    result["role_models"] = parsed_models
    return result


def load_dual_profiles(raw: Any) -> dict[str, dict[str, Any]]:
    """Validate and return a detached copy of the two dual team profiles.

    ``raw`` may be the parsed JSON body (with a ``profiles`` key) or a mapping
    of ``{profile_name: profile_body}``.
    """
    if isinstance(raw, Mapping) and "profiles" in raw and isinstance(raw["profiles"], Mapping):
        raw = raw["profiles"]
    data = _require_mapping(raw, "dual team profiles")
    keys = set(data.keys())
    expected = set(PROFILE_NAMES)
    if keys != expected:
        raise SwitchError(
            f"dual team profiles must be exactly {sorted(expected)}; got {sorted(keys)}"
        )
    return {name: _validated_profile(name, data[name]) for name in PROFILE_NAMES}


def load_dual_profiles_file(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load and validate the dual team profiles from a JSON file."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SwitchError(f"cannot load dual team profiles: {type(exc).__name__}") from None
    return load_dual_profiles(raw)


# --------------------------------------------------------------------------- #
# Profile accessors
# --------------------------------------------------------------------------- #

def max_level(profiles: Mapping[str, Any], name: str) -> int:
    name = resolve_profile(name)
    return int(profiles[name]["max_level"])


def levels_for(profiles: Mapping[str, Any], name: str) -> tuple[int, ...]:
    name = resolve_profile(name)
    return tuple(sorted(int(k) for k in profiles[name]["levels"].keys()))


def roles_for_level(profiles: Mapping[str, Any], name: str, level: int) -> tuple[str, ...]:
    name = resolve_profile(name)
    if level not in range(1, max_level(profiles, name) + 1):
        raise SwitchError(f"level {level} out of range for profile {name}")
    return tuple(profiles[name]["levels"][str(level)])


def role_models(profiles: Mapping[str, Any], name: str) -> dict[str, str]:
    name = resolve_profile(name)
    return dict(profiles[name]["role_models"])


def is_free_profile(name: str) -> bool:
    return resolve_profile(name) == FREE_PROFILE


# --------------------------------------------------------------------------- #
# Runtime normalization (fail-closed)
# --------------------------------------------------------------------------- #

def _runtime_fields(entry: Any) -> dict[str, Any]:
    """Normalize a runtime entry into active/price_known/balance fields.

    Accepts a mapping, or a ``ModelRuntime``-like object. Missing or malformed
    values default to fail-closed (inactive / unknown / insufficient).
    """
    out = {"active": False, "price_known": False, "balance_sufficient": False}
    if entry is None:
        return out
    if isinstance(entry, ModelRuntime):
        out["active"] = bool(entry.active)
        # paid models are never "verified_free" (that would be a lie about
        # free pricing); treat a known non-unknown status as "price known".
        out["price_known"] = entry.pricing_status not in ("unknown", "", None)
        return out
    if isinstance(entry, Mapping):
        active = entry.get("active")
        out["active"] = bool(active) if isinstance(active, bool) else bool(active)
        price_known = entry.get("price_known")
        if isinstance(price_known, bool):
            out["price_known"] = price_known
        else:
            status = entry.get("pricing_status")
            out["price_known"] = status not in ("unknown", "", None)
        balance = entry.get("balance_sufficient")
        out["balance_sufficient"] = bool(balance) if isinstance(balance, bool) else False
        return out
    return out


def _free_admission(
    model_id: str,
    *,
    routing_config: Mapping[str, Any],
    active_models: Any,
    anymodel_catalog: Any,
    anymodel_catalog_error: str | None,
    now: Any,
) -> Any:
    """Delegate free-model admission to the single canonical gate."""
    return evaluate_admission(
        model_id,
        policy=routing_config,
        active_models=active_models,
        catalog=anymodel_catalog,
        catalog_error=anymodel_catalog_error,
        now=now,
    )


# --------------------------------------------------------------------------- #
# Per-role eligibility (the fail-closed engine)
# --------------------------------------------------------------------------- #

def evaluate_role_model(
    profile_name: str,
    role: str,
    model_id: Any,
    *,
    profiles: Mapping[str, Any],
    routing_config: Mapping[str, Any] | None,
    runtime: Mapping[str, Any] | None,
    authorize_paid: bool = False,
    anymodel_catalog: Any = None,
    anymodel_catalog_error: str | None = None,
    now: Any = None,
) -> dict[str, Any]:
    """Fail-closed per-role model eligibility for one profile.

    Returns a decision dict. Never raises; ineligible models are reported with
    a machine-readable ``reason`` and ``allowed=False``.
    """
    name = resolve_profile(profile_name)
    profile = profiles[name]
    parsed = split_model_id(model_id)
    if parsed is None:
        return _deny("denied_invalid_model_id")
    provider, model = parsed
    provider_cf = provider.casefold()
    free = name == FREE_PROFILE
    is_auditor_role = (role == "auditor")

    # The Auditor role is always free in both profiles.
    if is_auditor_role:
        if provider_cf == "beget":
            return _deny("denied_auditor_must_be_free")
        decision = _free_admission(
            str(model_id), routing_config=routing_config or {},
            active_models=_active_set(runtime), anymodel_catalog=anymodel_catalog,
            anymodel_catalog_error=anymodel_catalog_error, now=now,
        )
        if decision is None or not decision.allowed:
            return _deny(
                decision.reason if decision is not None else "denied_policy_error"
            )
        return {
            "allowed": True,
            "reason": "opencode_verified_free",
            "pricing_status": "verified_free",
            "provider": "opencode",
            "model": model,
            "paid": False,
            "paid_authorized": False,
        }

    if free:
        # FREE profile: beget is forbidden; paid AnyModel is denied by the gate.
        if provider_cf == "beget":
            return _deny("denied_beget_forbidden_in_free")
        if provider_cf not in (OPENCODE_PROVIDER, ANYMODEL_PROVIDER):
            return _deny("denied_unknown_provider")
        decision = _free_admission(
            str(model_id), routing_config=routing_config or {},
            active_models=_active_set(runtime), anymodel_catalog=anymodel_catalog,
            anymodel_catalog_error=anymodel_catalog_error, now=now,
        )
        if decision is None or not decision.allowed:
            return _deny(
                decision.reason if decision is not None else "denied_policy_error"
            )
        return {
            "allowed": True,
            "reason": "opencode_or_anymodel_verified_free",
            "pricing_status": "verified_free",
            "provider": provider,
            "model": model,
            "paid": False,
            "paid_authorized": False,
        }

    # BEGET profile: paid models require explicit approval + verified runtime.
    if provider_cf not in ("beget", OPENCODE_PROVIDER, ANYMODEL_PROVIDER):
        return _deny("denied_unknown_provider")
    if provider_cf in (OPENCODE_PROVIDER, ANYMODEL_PROVIDER):
        # Non-auditor free model inside BEGET would be an implicit downgrade.
        return _deny("denied_auto_switch_to_free_forbidden")
    if not bool(profile.get("beget_allowed")):
        return _deny("denied_beget_not_allowed")
    if not bool(profile.get("paid_models_enabled")):
        return _deny("denied_paid_models_disabled")
    if not authorize_paid:
        return _deny("denied_paid_requires_approval")

    fields = _runtime_fields((runtime or {}).get(str(model_id)))
    if not fields["active"]:
        return _deny("denied_runtime_unknown")
    if not fields["price_known"]:
        return _deny("denied_price_unknown")
    if not fields["balance_sufficient"]:
        return _deny("denied_insufficient_balance")
    return {
        "allowed": True,
        "reason": "beget_paid_authorized_plan_only",
        "pricing_status": "paid_authorized_plan_only",
        "provider": provider,
        "model": model,
        "paid": True,
        "paid_authorized": True,
    }


def _deny(reason: str, *, provider: str | None = None, model: str | None = None) -> dict[str, Any]:
    return {
        "allowed": False,
        "reason": reason,
        "pricing_status": reason,
        "provider": provider,
        "model": model,
        "paid": False,
        "paid_authorized": False,
    }


def _active_set(runtime: Mapping[str, Any] | None) -> Any:
    """Build the active-model ID set used by the canonical free gate."""
    if not runtime:
        return None
    active: set[str] = set()
    for model_id in runtime:
        if not isinstance(model_id, str):
            continue
        fields = _runtime_fields(runtime[model_id])
        if fields["active"]:
            active.add(model_id)
    return active


# --------------------------------------------------------------------------- #
# Route building and switch
# --------------------------------------------------------------------------- #

def build_switch_route(
    profile_name: str,
    task: str,
    *,
    profiles: Mapping[str, Any],
    routing_config: Mapping[str, Any] | None,
    runtime: Mapping[str, Any] | None,
    authorize_paid: bool = False,
    anymodel_catalog: Any = None,
    anymodel_catalog_error: str | None = None,
    now: Any = None,
) -> dict[str, Any]:
    """Build a PLAN_ONLY route for one dual team, reusing L1-L6 classification.

    The six-level *complexity* classification comes from ``model_selection``
    unchanged. The profile's own independent level list (1..max_level) then
    decides whether the classified level is executable by this team. A task
    classified above ``max_level`` is refused and returned as ``HOLD`` with an
    escalation recommendation rather than being silently downgraded.
    """
    name = resolve_profile(profile_name)
    profile = profiles[name]
    if not isinstance(task, str) or not task.strip():
        raise SwitchError("task description is required")

    classification = classify_task(task, routing_config or {})
    level = classification.level
    level_name = classification.name

    max_lvl = int(profile["max_level"])
    if level > max_lvl:
        return {
            "profile": name,
            "kind": profile["kind"],
            "level": level,
            "level_name": level_name,
            "classification_reasons": list(classification.reasons),
            "status": "HOLD",
            "hold_reason": (
                f"уровень {level} превышает максимум профиля {name} (L{max_lvl}); "
                "требуется явное переключение профиля или решение владельца"
            ),
            "escalate_to": BEGET_PROFILE if name == FREE_PROFILE else None,
            "roles": [],
            "execution_status": "PLAN_ONLY",
            "execution_authorized": False,
            "paid_inference_authorized": False,
            "paid_models_enabled": bool(profile.get("paid_models_enabled")),
            "automatic_paid_fallback": bool(profile.get("automatic_paid_fallback")),
        }

    models = profile["role_models"]
    assignments: list[dict[str, Any]] = []
    paid_authorized = False
    for role in profile["levels"][str(level)]:
        model_id = models.get(role)
        if model_id is None:
            assignments.append({
                "role": role,
                "model_id": None,
                "provider": None,
                "model": None,
                "allowed": False,
                "reason": "role_model_missing",
                "pricing_status": "role_model_missing",
                "paid": False,
                "paid_authorized": False,
            })
            continue
        decision = evaluate_role_model(
            name, role, model_id, profiles=profiles, routing_config=routing_config,
            runtime=runtime, authorize_paid=authorize_paid,
            anymodel_catalog=anymodel_catalog,
            anymodel_catalog_error=anymodel_catalog_error, now=now,
        )
        if decision.get("paid_authorized"):
            paid_authorized = True
        assignments.append({
            "role": role,
            "model_id": model_id,
            "provider": decision.get("provider"),
            "model": decision.get("model"),
            "allowed": bool(decision.get("allowed")),
            "reason": decision.get("reason"),
            "pricing_status": decision.get("pricing_status"),
            "paid": bool(decision.get("paid")),
            "paid_authorized": bool(decision.get("paid_authorized")),
        })

    ready = [a for a in assignments if a["allowed"]]
    blocked = [a for a in assignments if not a["allowed"]]
    return {
        "profile": name,
        "kind": profile["kind"],
        "level": level,
        "level_name": level_name,
        "classification_reasons": list(classification.reasons),
        "status": "READY" if not blocked else "HOLD",
        "roles": assignments,
        "blocked_roles": [a["role"] for a in blocked],
        "execution_status": "PLAN_ONLY",
        "execution_authorized": False,
        "paid_inference_authorized": paid_authorized and authorize_paid,
        "paid_models_enabled": bool(profile.get("paid_models_enabled")),
        "automatic_paid_fallback": bool(profile.get("automatic_paid_fallback")),
        "budget_and_fallback_enforcement": DECLARATIVE_STATUS,
    }


def switch_profile(
    current: Any,
    requested: Any,
    *,
    profiles: Mapping[str, Any],
) -> dict[str, Any]:
    """Describe an explicit profile switch (never mutates either profile).

    The switch is always allowed because it is an explicit user choice; the
    result records the from/to profiles and the policy deltas so the caller can
    apply them (team profile, routing, roles, fallback and cost policy).
    """
    from_name = resolve_profile(current)
    to_name = resolve_profile(requested)
    from_profile = profiles[from_name]
    to_profile = profiles[to_name]
    return {
        "status": "SWITCHED",
        "from": from_name,
        "to": to_name,
        "from_kind": from_profile["kind"],
        "to_kind": to_profile["kind"],
        "from_max_level": int(from_profile["max_level"]),
        "to_max_level": int(to_profile["max_level"]),
        "beget_allowed": bool(to_profile["beget_allowed"]),
        "paid_models_enabled": bool(to_profile["paid_models_enabled"]),
        "automatic_paid_fallback": bool(to_profile["automatic_paid_fallback"]),
        "auditor": to_profile["auditor"],
    }