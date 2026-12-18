"""Deterministic, fail-closed team/model router for Telegram task intake.

The router only recommends models admitted by the single canonical gate
``provider_policy.admitted_free_candidates`` (the same gate used by the
OpenCode dispatcher). Paid Beget models remain disabled until an explicit
budget switch is configured by the owner. This module does not execute tools.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_POLICY = Path(__file__).resolve().parents[2] / "config" / "model-routing.json"
PROVIDER_POLICY_PATH = (
    Path(__file__).resolve().parents[1] / "opencode" / "provider_policy.py"
)

_PROVIDER_POLICY_MODULE: Any = None


def _load_provider_policy() -> Any:
    """Load provider_policy.py by path (no dependency on sys.path)."""
    global _PROVIDER_POLICY_MODULE
    if _PROVIDER_POLICY_MODULE is not None:
        return _PROVIDER_POLICY_MODULE
    spec = importlib.util.spec_from_file_location(
        "_uat_router_provider_policy", PROVIDER_POLICY_PATH
    )
    if spec is None or spec.loader is None:
        raise RoutingError("Не удалось загрузить provider_policy.py.")
    module = importlib.util.module_from_spec(spec)
    sys.modules["_uat_router_provider_policy"] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop("_uat_router_provider_policy", None)
        raise RoutingError("Не удалось загрузить provider_policy.py.") from None
    _PROVIDER_POLICY_MODULE = module
    return module


class RoutingError(ValueError):
    pass


def load_policy(path: str | Path = DEFAULT_POLICY) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        policy = json.load(stream)
    if policy.get("version") != 1 or not isinstance(policy.get("levels"), dict):
        raise RoutingError("Unsupported or invalid routing policy")
    return policy


def active_model_ids(provider_data: Any) -> set[str]:
    """Return provider/model IDs explicitly marked active by OpenCode."""
    result: set[str] = set()
    providers = provider_data.get("all", []) if isinstance(provider_data, dict) else []
    if not isinstance(providers, list):
        return result
    for provider in providers:
        if not isinstance(provider, dict):
            continue
        provider_id = str(provider.get("id", "")).strip()
        models = provider.get("models", {})
        if not provider_id or not isinstance(models, dict):
            continue
        for model_id, metadata in models.items():
            if isinstance(metadata, dict) and metadata.get("status") == "active":
                result.add(f"{provider_id}/{model_id}")
    return result


def _contains_any(text: str, needles: list[str]) -> bool:
    return any(item in text for item in needles)


def classify_level(prompt: str, policy: dict[str, Any]) -> tuple[int, list[str]]:
    text = prompt.casefold()
    rules = policy.get("classification", {})
    # Risk indicators always win, irrespective of task size.
    if _contains_any(text, rules.get("critical", [])):
        return 6, ["Обнаружен признак production/данных/доступов/инфраструктуры/финансового риска"]
    if _contains_any(text, rules.get("strategic", [])):
        return 5, ["Обнаружен многоэтапный или межпроектный масштаб"]
    if _contains_any(text, rules.get("expert", [])):
        return 4, ["Обнаружена архитектурная, security или высокая техническая неопределённость"]
    if _contains_any(text, rules.get("advanced", [])):
        return 3, ["Обнаружена интеграция или несколько компонентов"]
    if _contains_any(text, rules.get("standard", [])):
        return 2, ["Обнаружена ограниченная задача разработки/документации"]
    return 1, ["По тексту не выявлены признаки повышенной сложности; требуется уточнение при неясном риске"]


def _domain_roles(prompt: str) -> list[str]:
    text = prompt.casefold()
    roles: list[str] = []
    groups = [
        (("дизайн", "интерфейс", "ux", "ui", "макет", "figma"), "designer"),
        (("исслед", "сравни", "найди", "изучи", "документац", "конкурент"), "researcher"),
        (("метрик", "аналит", "отчёт", "отчет", "данные", "рассчитай"), "analyst"),
        (("сервер", "деплой", "deploy", "ci/cd", "docker", "systemd", "инфраструктур"), "devops"),
        (("безопас", "уязв", "доступ", "секрет", "ключ"), "security"),
        (("текст", "контент", "seo", "публикац", "перевод"), "content_manager"),
    ]
    for keywords, role in groups:
        if any(word in text for word in keywords):
            roles.append(role)
    return roles


def build_route(prompt: str, provider_data: Any, policy: dict[str, Any] | None = None,
                requested_level: int | None = None) -> dict[str, Any]:
    if not isinstance(prompt, str) or not prompt.strip():
        raise RoutingError("Task text is empty")
    policy = policy or load_policy()
    detected_level, reasons = classify_level(prompt, policy)
    level = max(detected_level, requested_level or 1)
    if level not in range(1, 7):
        raise RoutingError("Requested level must be between 1 and 6")

    level_config = policy["levels"][str(level)]
    roles = list(level_config["roles"])
    for role in _domain_roles(prompt):
        if role not in roles:
            roles.append(role)

    available = active_model_ids(provider_data)
    paid_enabled = bool(policy.get("paid_models_enabled", False))
    assignments = []
    for role in roles:
        candidates = policy.get("role_candidates", {}).get(role, [])
        # Single canonical admission gate (shared with the OpenCode dispatcher).
        # Unknown providers/prices and paid models are denied consistently.
        eligible = _load_provider_policy().admitted_free_candidates(
            candidates,
            policy=policy,
            active_models=available,
        )
        assignments.append({
            "role": role,
            "label": policy.get("role_labels_ru", {}).get(role, role),
            "selected_model": eligible[0] if eligible else None,
            "eligible_candidates": eligible,
            "status": "READY" if eligible else "NO_ACTIVE_MODEL",
        })

    return {
        "level": level,
        "level_name": level_config["name"],
        "reasons": reasons,
        "roles": assignments,
        "available_model_count": len(available),
        "paid_models_enabled": paid_enabled,
        "automatic_paid_fallback": bool(policy.get("automatic_paid_fallback", False)),
        "execution_mode": "PLAN_ONLY",
        "mutations_allowed": False,
        "needs_independent_review": bool(level_config.get("reviewer", False)),
        "status": "ROUTED" if any(item["status"] == "READY" for item in assignments) else "HOLD_NO_ACTIVE_MODELS",
    }


def format_route(route: dict[str, Any]) -> str:
    lines = [
        f"Маршрут Lead: L{route['level']} — {route['level_name']}",
        "Основание: " + "; ".join(route["reasons"]),
        "Назначения (только модели, активные в OpenCode):",
    ]
    for item in route["roles"]:
        model = item["selected_model"] or "нет активной модели — HOLD"
        lines.append(f"• {item['label']}: {model}")
    lines.append("Независимая проверка: " + ("обязательна" if route["needs_independent_review"] else "по необходимости"))
    lines.append("Режим: PLAN ONLY; изменение файлов и выполнение команд не запускаются.")
    if not route["paid_models_enabled"]:
        lines.append("Платные Beget-модели отключены; автоматического платного fallback нет.")
    if route["status"] != "ROUTED":
        lines.append("Статус: HOLD — нет подтверждённых активных моделей для назначения.")
    return "\n".join(lines)
