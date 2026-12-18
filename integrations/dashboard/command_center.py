"""UAT AI Command Center — real-data state builder (16 modules) + i18n.

This module produces the single source of truth JSON for the Command Center's
16 modules. It performs NO I/O and NO network calls: every value is derived from
caller-supplied real inputs (Model Hub catalog, routing policy, dual-team
profiles, task store projection, provider registry, change journal, runtime
flags, log paths). It never invents data: absent/unknown inputs are surfaced as
"UNKNOWN"/None, never as AVAILABLE or a fabricated metric.

Security: no secrets are accepted or emitted; API keys are represented only as
boolean "configured" flags.
"""
from __future__ import annotations

from typing import Any

# Short module labels, RU (default) and EN.
MODULE_LABELS: dict[str, dict[str, str]] = {
    "ru": {
        "overview": "Обзор",
        "system_health": "Здоровье системы",
        "live_activity": "Активность",
        "ai_team": "Команда ИИ",
        "task_center": "Центр задач",
        "dispatcher": "Диспетчер",
        "execution_history": "История выполнения",
        "model_hub": "Model Hub",
        "providers": "Провайдеры",
        "routing": "Маршрутизация",
        "team_levels": "Уровни команды",
        "model_ranking": "Рейтинг моделей (Top 10)",
        "benchmarks": "Бенчмарки",
        "budget_quotas": "Бюджет и квоты",
        "logs_audit": "Логи и аудит",
        "settings_security": "Настройки и безопасность",
    },
    "en": {
        "overview": "Overview",
        "system_health": "System Health",
        "live_activity": "Live Activity",
        "ai_team": "AI Team",
        "task_center": "Task Center",
        "dispatcher": "Dispatcher",
        "execution_history": "Execution History",
        "model_hub": "Model Hub",
        "providers": "Providers",
        "routing": "Routing",
        "team_levels": "Team Levels",
        "model_ranking": "Model Ranking (Top 10)",
        "benchmarks": "Benchmarks",
        "budget_quotas": "Budget & Quotas",
        "logs_audit": "Logs & Audit",
        "settings_security": "Settings & Security",
    },
}

MODULE_IDS = tuple(MODULE_LABELS["ru"].keys())

AUDITOR_MODEL = "opencode/nemotron-3.5-lightning-free"


def _counts(catalog: Any) -> dict[str, Any]:
    if catalog is None:
        return {"total": None, "available": None, "unavailable": None,
                "unverified": None, "by_provider": {}}
    entries = list(catalog.list())
    counts: dict[str, int] = {}
    for e in entries:
        counts[e.provider] = counts.get(e.provider, 0) + 1
    return {
        "total": len(entries),
        "available": sum(1 for e in entries if e.availability == "ACTIVE"),
        "unavailable": sum(1 for e in entries if e.availability == "INACTIVE"),
        "unverified": sum(1 for e in entries if e.availability == "UNKNOWN"),
        "by_provider": counts,
    }


def build_command_center_state(
    catalog: Any = None,
    policy: dict[str, Any] | None = None,
    dual_profiles: dict[str, Any] | None = None,
    *,
    providers: list[dict[str, Any]] | None = None,
    task_overview: dict[str, Any] | None = None,
    recent_tasks: list[dict[str, Any]] | None = None,
    journal: list[dict[str, Any]] | None = None,
    runtime_flags: dict[str, Any] | None = None,
    log_paths: list[str] | None = None,
    anymodel_key_configured: bool | None = None,
    model_hub_token_configured: bool | None = None,
    dispatcher_roles: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Assemble the 16 module payloads from real inputs."""
    policy = policy if isinstance(policy, dict) else {}
    dual = dual_profiles if isinstance(dual_profiles, dict) else {}
    flags = runtime_flags if isinstance(runtime_flags, dict) else {}
    counts = _counts(catalog)

    profiles = dual.get("profiles", {}) if isinstance(dual.get("profiles"), dict) else {}
    free = profiles.get("UAT-FREE-5", {}) if isinstance(profiles, dict) else {}
    beget = profiles.get("UAT-BEGET-6", {}) if isinstance(profiles, dict) else {}

    paid_enabled = bool(policy.get("paid_models_enabled", False))
    auto_fallback = bool(policy.get("automatic_paid_fallback", False))
    provider_policy = policy.get("provider_policy", {}) if isinstance(policy.get("provider_policy"), dict) else {}
    allowed_providers = provider_policy.get("allowed_providers", [])

    budget = policy.get("budget", {}) if isinstance(policy.get("budget"), dict) else {}

    # Rankings/benchmarks: no verified data exists; never fabricate.
    ranking = {
        "status": "UNKNOWN",
        "items": [],
        "reason": "no_verified_benchmark_data",
    }

    role_candidates = policy.get("role_candidates", {}) if isinstance(policy.get("role_candidates"), dict) else {}
    roles = sorted(role_candidates.keys())

    return {
        "overview": {
            "mode": "READ_ONLY",
            "loopback_only": True,
            "execution_enabled": False,
            "model_counts": counts,
            "auditor": AUDITOR_MODEL,
            "paid_models_enabled": paid_enabled,
            "automatic_paid_fallback": auto_fallback,
        },
        "system_health": {
            "components": {
                "model_hub": {
                    "running": flags.get("model_hub_running"),
                    "catalog_models": counts["total"],
                    "catalog_reconciled": flags.get("catalog_reconciled"),
                },
                "opencode": {
                    "reachable": flags.get("opencode_reachable"),
                    "uat_provider_connected": flags.get("opencode_uat_connected"),
                },
                "dashboard": {
                    "running": flags.get("dashboard_running"),
                },
                "sleepytoken": {
                    "cli_installed": flags.get("sleepytoken_installed"),
                    "bridge_ready": flags.get("sleepytoken_bridge_ready"),
                },
            },
        },
        "live_activity": {
            "task_overview": task_overview if isinstance(task_overview, dict) else None,
        },
        "ai_team": {
            "roles": roles,
            "role_candidates": role_candidates,
            "auditor": AUDITOR_MODEL,
            "auditor_policy": "always_free",
        },
        "task_center": {
            "counts": (task_overview.get("counts") if isinstance(task_overview, dict) else None),
            "total": (task_overview.get("total") if isinstance(task_overview, dict) else None),
        },
        "dispatcher": {
            "single_dispatcher": True,
            "admission_gate": "provider_policy",
            "mandatory_roles": ["lead", "qa", "auditor"],
            "role_to_agent": dispatcher_roles if isinstance(dispatcher_roles, dict) else {},
            "paid_models_enabled": paid_enabled,
            "automatic_paid_fallback": auto_fallback,
        },
        "execution_history": {
            "recent_tasks": recent_tasks if isinstance(recent_tasks, list) else [],
        },
        "model_hub": {
            "endpoint": "http://127.0.0.1:8787/v1",
            "model_counts": counts,
            "catalog_status": "DECLARATIVE_ONLY_NOT_RUNTIME_VERIFIED",
        },
        "providers": {
            "registrations": providers if isinstance(providers, list) else [],
            "anymodel_api_key_configured": anymodel_key_configured,
        },
        "routing": {
            "allowed_providers": allowed_providers,
            "levels": policy.get("levels", {}) if isinstance(policy.get("levels"), dict) else {},
            "paid_models_enabled": paid_enabled,
            "automatic_paid_fallback": auto_fallback,
            "unknown_pricing": "DENY",
        },
        "team_levels": {
            "UAT-FREE-5": {
                "max_level": free.get("max_level"),
                "levels": free.get("levels", {}),
                "role_models": free.get("role_models", {}),
                "auditor": free.get("auditor"),
            },
            "UAT-BEGET-6": {
                "max_level": beget.get("max_level"),
                "levels": beget.get("levels", {}),
                "role_models": beget.get("role_models", {}),
                "auditor": beget.get("auditor"),
            },
        },
        "model_ranking": ranking,
        "benchmarks": ranking,
        "budget_quotas": {
            "status": budget.get("status", "DECLARATIVE_SCHEMA_ONLY_NOT_ENFORCED"),
            "per_call_limit": budget.get("per_call_limit"),
            "quota_status": "UNKNOWN",
        },
        "logs_audit": {
            "journal": journal if isinstance(journal, list) else [],
            "log_paths": log_paths if isinstance(log_paths, list) else [],
        },
        "settings_security": {
            "read_only": True,
            "loopback_only": True,
            "execution_enabled": False,
            "model_hub_token_configured": model_hub_token_configured,
            "anymodel_api_key_configured": anymodel_key_configured,
            "ui": {
                "languages": sorted(MODULE_LABELS.keys()),
                "themes": ["dark", "light"],
                "default_language": "ru",
            },
        },
    }
