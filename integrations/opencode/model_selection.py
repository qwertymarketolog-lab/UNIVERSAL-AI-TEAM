"""Deterministic six-level team and model selection.

This module is intentionally side-effect free: it does not call OpenCode,
providers, GitHub, shell commands, or model APIs. Runtime availability and
pricing must be supplied by a trusted inventory. Unknown values fail closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

try:  # Imported by tests with integrations/opencode on sys.path.
    from provider_policy import admitted_free_candidates
except ImportError:  # Package-style import fallback.
    from .provider_policy import admitted_free_candidates


class RoutingError(ValueError):
    """Raised when a safe route cannot be established."""


@dataclass(frozen=True)
class ModelRuntime:
    active: bool
    pricing_status: str
    capabilities: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ModelChoice:
    role: str
    model_id: str
    level: int
    pricing_status: str


@dataclass(frozen=True)
class TaskClassification:
    level: int
    name: str
    matched_categories: tuple[str, ...]
    reasons: tuple[str, ...]

    @property
    def level_name(self) -> str:
        return self.name


def classify_task(
    task: str,
    config: Mapping[str, Any],
    *,
    production_impact: bool = False,
    data_loss_risk: bool = False,
    security_boundary_change: bool = False,
    infrastructure_change: bool = False,
    financial_impact: bool = False,
) -> TaskClassification:
    """Select the highest matching level; explicit critical flags force L6."""
    if not isinstance(task, str) or not task.strip():
        raise RoutingError("task description is required")

    levels = config.get("levels", {})
    if not all(str(n) in levels for n in range(1, 7)):
        raise RoutingError("routing config must define all six levels")

    text = task.casefold()
    categories = config.get("classification", {})
    matched: list[str] = []
    reasons: list[str] = []

    critical_flags = {
        "production_impact": production_impact,
        "data_loss_risk": data_loss_risk,
        "security_boundary_change": security_boundary_change,
        "infrastructure_change": infrastructure_change,
        "financial_impact": financial_impact,
    }
    active_flags = [name for name, enabled in critical_flags.items() if enabled]
    if active_flags:
        matched.append("critical")
        reasons.extend(active_flags)

    priority = [
        ("critical", 6),
        ("strategic", 5),
        ("expert", 4),
        ("advanced", 3),
        ("standard", 2),
    ]
    for category, _level in priority:
        terms = categories.get(category, [])
        hits = [term for term in terms if isinstance(term, str) and term.casefold() in text]
        if hits:
            matched.append(category)
            reasons.extend(f"{category}:{term}" for term in hits)

    if active_flags or "critical" in matched:
        selected = 6
    elif "strategic" in matched:
        selected = 5
    elif "expert" in matched:
        selected = 4
    elif "advanced" in matched:
        selected = 3
    elif "standard" in matched:
        selected = 2
    else:
        selected = 1

    level = levels[str(selected)]
    return TaskClassification(
        level=selected,
        name=str(level["name"]),
        matched_categories=tuple(matched),
        reasons=tuple(reasons) or ("no higher-complexity signals; default simple",),
    )


def roles_for_level(level: int, config: Mapping[str, Any]) -> tuple[str, ...]:
    """Return configured role sequence for a validated level."""
    if level not in range(1, 7):
        raise RoutingError("level must be between 1 and 6")
    try:
        roles = config["levels"][str(level)]["roles"]
    except (KeyError, TypeError) as exc:
        raise RoutingError(f"missing role definition for level {level}") from exc
    if not isinstance(roles, list) or not roles:
        raise RoutingError(f"level {level} has no roles")
    return tuple(roles)


def select_model(
    role: str,
    level: int,
    config: Mapping[str, Any],
    runtime: Mapping[str, ModelRuntime],
    *,
    required_capabilities: frozenset[str] = frozenset(),
) -> ModelChoice:
    """Choose the first role candidate that is active and policy-eligible.

    Admission is delegated to the single canonical gate
    ``provider_policy.admitted_free_candidates``, so the provider, free-model
    policy and active-runtime checks are identical to the OpenCode dispatcher
    and the Telegram router. The caller-supplied ``runtime`` mapping is used
    only to derive the set of active models and to enforce any required
    capabilities; ``pricing_status`` is not trusted as proof of free pricing.

    Paid models remain denied. Unknown availability/pricing and paid models
    are denied by default.
    """
    if level not in range(1, 7):
        raise RoutingError("level must be between 1 and 6")
    candidates = config.get("role_candidates", {}).get(role)
    if not isinstance(candidates, list) or not candidates:
        raise RoutingError(f"no model candidates configured for role {role!r}")

    active_models = {
        model_id
        for model_id, status in runtime.items()
        if isinstance(model_id, str) and isinstance(status, ModelRuntime) and status.active
    }
    admitted = admitted_free_candidates(
        candidates,
        policy=config,
        active_models=active_models,
    )

    for model_id in admitted:
        status = runtime.get(model_id)
        if status is None or not isinstance(status, ModelRuntime):
            continue
        if not required_capabilities.issubset(status.capabilities):
            continue
        return ModelChoice(role, model_id, level, "verified_free")

    raise RoutingError(
        f"no eligible active model for role {role!r}; "
        "unknown availability/pricing and paid models are denied by default"
    )


def build_team_route(
    task: str,
    config: Mapping[str, Any],
    runtime: Mapping[str, ModelRuntime],
    *,
    required_capabilities_by_role: Mapping[str, frozenset[str]] | None = None,
    critical_flags: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    """Build a complete role-to-model plan without starting any agent."""
    flags = dict(critical_flags or {})
    classification = classify_task(task, config, **flags)
    roles = roles_for_level(classification.level, config)
    capabilities = required_capabilities_by_role or {}
    assignments = []
    for role in roles:
        choice = select_model(
            role,
            classification.level,
            config,
            runtime,
            required_capabilities=capabilities.get(role, frozenset()),
        )
        assignments.append({
            "role": role,
            "model_id": choice.model_id,
            "pricing_status": choice.pricing_status,
            "execution_status": "PLAN_ONLY",
        })
    return {
        "level": classification.level,
        "level_name": classification.name,
        "classification_reasons": list(classification.reasons),
        "roles": assignments,
        "execution_authorized": False,
        "paid_inference_authorized": False,
    }
