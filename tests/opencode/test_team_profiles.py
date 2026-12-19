import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_selection import ModelRuntime, classify_task, roles_for_level
from team_profiles import (
    DECLARATIVE_ENFORCEMENT_STATUS,
    PROFILE_NAMES,
    PROFILE_ROLES,
    AttemptRecord,
    BudgetLimits,
    FallbackRecord,
    ProfilingError,
    budget_limits_from_config,
    build_profile_route,
    classify_pricing_status,
    evaluate_budget,
    is_permitted_fallback_reason,
    is_within_budget,
    plan_fallback,
    profile_models,
    select_profile,
    validate_profiles,
)


CONFIG = json.loads((ROOT / "config" / "model-routing.json").read_text(encoding="utf-8"))

EXPECTED_PROFILES = {
    "FREE": {
        "lead": "opencode/deepseek-v4.1-flash-free",
        "architect": "opencode/deepseek-v4.1-flash-free",
        "coder": "opencode/deepseek-v4.1-flash-free",
        "qa": "opencode/deepseek-v4.1-flash-free",
        "auditor": "opencode/nemotron-3.5-lightning-free",
        "designer": "opencode/mimo-v2.6-flash-free",
        "build": "opencode/deepseek-v4.1-flash-free",
    },
    "ECONOMY": {
        "lead": "beget/deepseek-v4-pro-0813",
        "architect": "beget/glm-5.3",
        "coder": "beget/qwen3-coder-next",
        "qa": "beget/glm-5.3",
        "auditor": "opencode/nemotron-3.5-lightning-free",
        "designer": "opencode/mimo-v2.6-flash-free",
        "build": "beget/deepseek-v4.1-flash-1017",
    },
    "ARCHITECT": {
        "lead": "beget/claude-sonnet-5.5",
        "architect": "beget/claude-opus-5.5",
        "coder": "beget/qwen3-coder-next",
        "qa": "beget/glm-5.3",
        "auditor": "opencode/nemotron-3.5-lightning-free",
        "designer": "opencode/mimo-v2.6-flash-free",
        "build": "beget/deepseek-v4.1-flash-1017",
    },
    "DEVELOPER": {
        "lead": "beget/deepseek-v4-pro-0813",
        "architect": "beget/glm-5.3",
        "coder": "beget/gemini-4-neon",
        "qa": "beget/qwen3-coder-next",
        "auditor": "opencode/nemotron-3.5-lightning-free",
        "designer": "opencode/mimo-v2.6-flash-free",
        "build": "beget/deepseek-v4.1-flash-1017",
    },
    "QA": {
        "lead": "beget/glm-5.3",
        "architect": "beget/gemini-3.1-pro",
        "coder": "beget/qwen3-coder-next",
        "qa": "beget/gpt-6.2-astra",
        "auditor": "opencode/nemotron-3.5-lightning-free",
        "designer": "opencode/mimo-v2.6-flash-free",
        "build": "beget/deepseek-v4.1-flash-1017",
    },
    "PREMIUM": {
        "lead": "beget/gpt-6-astra",
        "architect": "beget/claude-opus-5.5",
        "coder": "beget/gpt-6.2-sol",
        "qa": "beget/claude-sonnet-5.5",
        "auditor": "opencode/nemotron-3.5-lightning-free",
        "designer": "beget/claude-haiku-5.5",
        "build": "beget/deepseek-v4.1-flash-1017",
    },
}


def free_runtime_all_verified():
    ids = {
        model_id
        for profile in EXPECTED_PROFILES.values()
        for model_id in profile.values()
        if model_id.startswith("opencode/")
    }
    return {
        model_id: ModelRuntime(
            active=True,
            pricing_status="verified_free",
            capabilities=frozenset({"text", "tools"}),
        )
        for model_id in ids
    }


class ProfileConfigTests(unittest.TestCase):
    def test_config_keeps_paid_flags_false_and_existing_sections(self):
        self.assertIs(CONFIG["paid_models_enabled"], False)
        self.assertIs(CONFIG["automatic_paid_fallback"], False)
        self.assertIs(CONFIG["model_selection_policy"]["paid_models_enabled"], False)
        self.assertIs(
            CONFIG["model_selection_policy"]["automatic_paid_fallback"], False
        )
        for level in range(1, 7):
            self.assertIn(str(level), CONFIG["levels"])
            self.assertIn("roles", CONFIG["levels"][str(level)])
        self.assertTrue(CONFIG["role_candidates"])

    def test_all_six_profiles_validate_with_exact_roles_and_models(self):
        validated = validate_profiles(CONFIG)
        self.assertEqual(set(validated), set(PROFILE_NAMES))
        self.assertEqual(len(validated), 6)
        self.assertEqual(set(PROFILE_ROLES), {
            "lead", "architect", "coder", "qa", "auditor", "designer", "build"
        })
        for name in PROFILE_NAMES:
            self.assertEqual(set(validated[name]), set(PROFILE_ROLES))
            self.assertEqual(validated[name], EXPECTED_PROFILES[name])
            self.assertEqual(
                select_profile(name, CONFIG),
                EXPECTED_PROFILES[name],
            )
            self.assertEqual(
                profile_models(name, CONFIG),
                tuple(EXPECTED_PROFILES[name][role] for role in PROFILE_ROLES),
            )
            self.assertEqual(
                profile_models(select_profile(name, CONFIG), CONFIG),
                tuple(EXPECTED_PROFILES[name][role] for role in PROFILE_ROLES),
            )

    def test_select_profile_is_immutable_view(self):
        profile = select_profile("FREE", CONFIG)
        with self.assertRaises(TypeError):
            profile["lead"] = "beget/gpt-6-astra"  # type: ignore[index]
        self.assertEqual(profile["lead"], "opencode/deepseek-v4.1-flash-free")

    def test_unknown_profile_name_rejected(self):
        with self.assertRaises(ProfilingError):
            select_profile("UNKNOWN", CONFIG)
        with self.assertRaises(ProfilingError):
            select_profile("free", CONFIG)
        with self.assertRaises(ProfilingError):
            build_profile_route("UNKNOWN", "Исправь функцию", CONFIG, {})
        with self.assertRaises(ProfilingError):
            plan_fallback("UNKNOWN", "lead", "timeout", CONFIG, {}, "attempt-1")

    def test_validation_rejects_missing_or_extra_profiles(self):
        missing = copy.deepcopy(CONFIG)
        del missing["team_profiles"]["PREMIUM"]
        with self.assertRaises(ProfilingError):
            validate_profiles(missing)

        extra = copy.deepcopy(CONFIG)
        extra["team_profiles"]["EXTRA"] = copy.deepcopy(
            extra["team_profiles"]["FREE"]
        )
        with self.assertRaises(ProfilingError):
            validate_profiles(extra)

        no_section = copy.deepcopy(CONFIG)
        del no_section["team_profiles"]
        with self.assertRaises(ProfilingError):
            validate_profiles(no_section)

    def test_validation_rejects_missing_extra_or_invalid_roles(self):
        missing_role = copy.deepcopy(CONFIG)
        del missing_role["team_profiles"]["FREE"]["build"]
        with self.assertRaises(ProfilingError):
            validate_profiles(missing_role)

        extra_role = copy.deepcopy(CONFIG)
        extra_role["team_profiles"]["FREE"]["security"] = (
            "opencode/deepseek-v4.1-flash-free"
        )
        with self.assertRaises(ProfilingError):
            validate_profiles(extra_role)

        invalid_values = ["", "no-slash", "/missing-provider", "missing-model/", None, 123]
        for invalid in invalid_values:
            config = copy.deepcopy(CONFIG)
            config["team_profiles"]["FREE"]["lead"] = invalid
            with self.assertRaises(ProfilingError):
                validate_profiles(config)

        whitespace = copy.deepcopy(CONFIG)
        whitespace["team_profiles"]["FREE"]["lead"] = " opencode/x-free "
        with self.assertRaises(ProfilingError):
            validate_profiles(whitespace)

    def test_config_budget_section_is_declarative_schema_only(self):
        budget = CONFIG["budget"]
        for key in (
            "per_call_limit", "per_task_limit", "per_team_limit",
            "warn_threshold_ratio", "stop_threshold_ratio", "actual_cost",
            "provider", "model", "role", "fallback_reason", "attempt_id",
            "timestamp", "result",
        ):
            self.assertIn(key, budget)
        self.assertEqual(budget["warn_threshold_ratio"], 0.7)
        self.assertEqual(budget["stop_threshold_ratio"], 1.0)
        for key in (
            "per_call_limit", "per_task_limit", "per_team_limit", "actual_cost",
            "provider", "model", "role", "fallback_reason", "attempt_id",
            "timestamp", "result",
        ):
            self.assertIsNone(budget[key])
        self.assertIs(budget["runtime_enforcement_wired"], False)
        self.assertIn("NOT_ENFORCED", budget["status"])
        limits = budget_limits_from_config(CONFIG)
        self.assertIsInstance(limits, BudgetLimits)
        self.assertIsNone(limits.per_call_limit)
        self.assertEqual(limits.warn_threshold_ratio, 0.7)
        self.assertEqual(limits.stop_threshold_ratio, 1.0)


class PricingAndSafetyTests(unittest.TestCase):
    def test_beget_is_always_paid_declared_not_authorized(self):
        runtime = {
            "beget/gpt-6.2-sol": ModelRuntime(
                active=True, pricing_status="verified_free"
            )
        }
        self.assertEqual(
            classify_pricing_status("beget/gpt-6.2-sol", runtime),
            "paid_declared_not_authorized",
        )
        self.assertEqual(
            classify_pricing_status("beget/unknown-model", {}),
            "paid_declared_not_authorized",
        )

    def test_unknown_or_non_free_models_are_not_treated_as_free(self):
        runtime = {
            "mystery/model": ModelRuntime(
                active=True, pricing_status="verified_free"
            ),
            "opencode/no-free-suffix": ModelRuntime(
                active=True, pricing_status="verified_free"
            ),
            "opencode/unknown-free": ModelRuntime(
                active=True, pricing_status="verified_free"
            ),
        }
        for model_id in ("mystery/model", "opencode/no-free-suffix"):
            self.assertNotEqual(
                classify_pricing_status(model_id, runtime), "verified_free"
            )
        self.assertEqual(
            classify_pricing_status("opencode/unknown-free", {}),
            "denied_runtime_unknown",
        )
        self.assertEqual(
            classify_pricing_status("opencode/unknown-free", runtime),
            "verified_free",
        )

    def test_unknown_price_and_inactive_models_block(self):
        model = "opencode/deepseek-v4.1-flash-free"
        cases = [
            {},
            {model: ModelRuntime(active=False, pricing_status="unknown")},
            {model: ModelRuntime(active=True, pricing_status="unknown")},
            {model: ModelRuntime(active=False, pricing_status="verified_free")},
            {model: ModelRuntime(active=True, pricing_status="verified_paid")},
        ]
        for runtime in cases:
            status = classify_pricing_status(model, runtime)
            self.assertNotEqual(status, "verified_free")
            self.assertIn("denied", status)

    def test_beget_route_roles_are_never_execution_authorized(self):
        runtime = {
            model: ModelRuntime(active=True, pricing_status="verified_free")
            for model in EXPECTED_PROFILES["PREMIUM"].values()
        }
        route = build_profile_route(
            "PREMIUM", "Исправь функцию", CONFIG, runtime
        )
        self.assertEqual(route["execution_status"], "PLAN_ONLY")
        self.assertIs(route["execution_authorized"], False)
        self.assertIs(route["paid_inference_authorized"], False)
        self.assertIs(route["paid_models_enabled"], False)
        self.assertIs(route["automatic_paid_fallback"], False)
        for item in route["roles"]:
            self.assertEqual(item["pricing_status"], "paid_declared_not_authorized")
            self.assertIs(item["execution_authorized"], False)
            self.assertEqual(item["execution_status"], "PLAN_ONLY")

    def test_unknown_profile_model_is_not_verified_free_for_execution(self):
        config = copy.deepcopy(CONFIG)
        config["team_profiles"]["ECONOMY"]["lead"] = "opencode/mystery-model"
        runtime = {
            "opencode/mystery-model": ModelRuntime(
                active=True, pricing_status="verified_free"
            )
        }
        route = build_profile_route("ECONOMY", "Исправь функцию", config, runtime)
        lead = next(item for item in route["roles"] if item["role"] == "lead")
        self.assertEqual(lead["pricing_status"], "denied_not_verified_free")
        self.assertIs(lead["execution_authorized"], False)
        self.assertIs(route["execution_authorized"], False)

    def test_free_profile_contains_no_paid_models_and_never_surfaces_paid(self):
        self.assertTrue(
            all(
                model.startswith("opencode/") and model.endswith("-free")
                for model in EXPECTED_PROFILES["FREE"].values()
            )
        )
        runtime = free_runtime_all_verified()
        route = build_profile_route("FREE", "Исправь функцию", CONFIG, runtime)
        self.assertEqual(route["execution_status"], "PLAN_ONLY")
        self.assertIs(route["execution_authorized"], False)
        for item in route["roles"]:
            self.assertTrue(item["model_id"].startswith("opencode/"))
            self.assertNotIn("beget/", item["model_id"])

        blocked = build_profile_route("FREE", "Исправь функцию", CONFIG, {})
        for item in blocked["roles"]:
            self.assertNotIn("beget/", item["model_id"])
            self.assertNotEqual(item["pricing_status"], "verified_free")

    def test_free_profile_rejects_declared_beget_in_route_and_fallback(self):
        config = copy.deepcopy(CONFIG)
        config["team_profiles"]["FREE"]["lead"] = "beget/gpt-6.2-sol"
        with self.assertRaises(ProfilingError):
            build_profile_route("FREE", "Исправь функцию", config, {})
        with self.assertRaises(ProfilingError):
            plan_fallback(
                "FREE", "lead", "timeout", config, {}, "attempt-1"
            )


class FallbackTests(unittest.TestCase):
    def test_fallback_only_for_permitted_transient_errors(self):
        for reason in ("timeout", "rate_limited", "temporary_unavailable"):
            self.assertTrue(is_permitted_fallback_reason(reason))
        for reason in ("invalid_request", "content_policy", "budget_exhausted", None):
            self.assertFalse(is_permitted_fallback_reason(reason))

        denied = plan_fallback(
            "FREE", "lead", "invalid_request", CONFIG,
            free_runtime_all_verified(), "attempt-denied",
        )
        self.assertIs(denied["allowed"], False)
        self.assertEqual(denied["status"], "FALLBACK_DENIED_NON_TRANSIENT_ERROR")
        self.assertIsNone(denied["fallback_model"])
        self.assertIsNone(denied["provider"])
        self.assertIsNone(denied["model"])
        self.assertIs(denied["execution_authorized"], False)
        self.assertIs(denied["paid_inference_authorized"], False)
        self.assertIsNone(denied["fallback_attempt_id"])
        self.assertEqual(denied["attempt_id"], "attempt-denied")
        self.assertEqual(len(denied["history"]), 1)
        self.assertEqual(denied["history"][0]["attempt_id"], "attempt-denied")

    def test_fallback_selects_same_profile_verified_free_and_preserves_attempt(self):
        runtime = free_runtime_all_verified()
        decision = plan_fallback(
            "ECONOMY", "lead", "timeout", CONFIG, runtime,
            "attempt-42", timestamp="2026-12-17T00:00:00Z",
        )
        self.assertIs(decision["allowed"], True)
        self.assertEqual(decision["status"], "PLAN_ONLY")
        self.assertEqual(decision["fallback_model"], "opencode/nemotron-3.5-lightning-free")
        self.assertNotIn("beget/", decision["fallback_model"])
        self.assertIn(
            decision["fallback_model"], profile_models("ECONOMY", CONFIG)
        )
        self.assertEqual(decision["pricing_status"], "verified_free")
        self.assertIs(decision["execution_authorized"], False)
        self.assertIs(decision["paid_inference_authorized"], False)
        self.assertEqual(
            decision["fallback_enforcement"], DECLARATIVE_ENFORCEMENT_STATUS
        )

        self.assertEqual(decision["attempt_id"], "attempt-42")
        self.assertEqual(decision["original_attempt_id"], "attempt-42")
        self.assertEqual(decision["fallback_attempt_id"], "attempt-42:fallback")
        self.assertEqual(decision["history"][0]["attempt_id"], "attempt-42")
        self.assertEqual(
            decision["history"][0]["model"],
            "beget/deepseek-v4-pro-0813",
        )
        self.assertEqual(decision["history"][1]["attempt_id"], "attempt-42:fallback")

        record = decision["record"]
        self.assertIsInstance(record, FallbackRecord)
        self.assertEqual(record.attempt_id, "attempt-42")
        self.assertEqual(record.original_attempt_id, "attempt-42")
        self.assertEqual(record.fallback_attempt_id, "attempt-42:fallback")
        self.assertEqual(record.model, "opencode/nemotron-3.5-lightning-free")
        self.assertEqual(record.fallback_reason, "timeout")
        self.assertEqual(record.timestamp, "2026-12-17T00:00:00Z")
        self.assertEqual(record.result, "PLAN_ONLY")
        self.assertIsNone(record.actual_cost)
        self.assertIs(record.execution_authorized, False)
        self.assertIs(record.paid_inference_authorized, False)

    def test_paid_profile_uses_only_verified_free_fallback(self):
        runtime = {
            model: ModelRuntime(active=True, pricing_status="verified_free")
            for model in EXPECTED_PROFILES["PREMIUM"].values()
        }
        decision = plan_fallback(
            "PREMIUM", "lead", "timeout", CONFIG, runtime, "attempt-premium",
        )
        self.assertIs(decision["allowed"], True)
        self.assertEqual(decision["status"], "PLAN_ONLY")
        self.assertEqual(decision["provider"], "opencode")
        self.assertTrue(decision["fallback_model"].endswith("-free"))
        self.assertIn(
            decision["fallback_model"], EXPECTED_PROFILES["PREMIUM"].values()
        )
        self.assertEqual(decision["pricing_status"], "verified_free")
        self.assertIs(decision["execution_authorized"], False)
        self.assertIs(decision["paid_inference_authorized"], False)
        self.assertIs(decision["record"].execution_authorized, False)
        self.assertIs(decision["record"].paid_inference_authorized, False)
        self.assertEqual(decision["attempt_id"], "attempt-premium")
        self.assertEqual(decision["record"].attempt_id, "attempt-premium")

    def test_fallback_denied_when_no_other_same_profile_free_model_verified(self):
        runtime = {
            "opencode/deepseek-v4.1-flash-free": ModelRuntime(
                active=True, pricing_status="verified_free"
            )
        }
        decision = plan_fallback(
            "FREE", "lead", "timeout", CONFIG, runtime, "attempt-free-no-alt",
        )
        self.assertIs(decision["allowed"], False)
        self.assertIsNone(decision["fallback_model"])
        self.assertEqual(len(decision["history"]), 1)
        self.assertEqual(decision["history"][0]["attempt_id"], "attempt-free-no-alt")

    def test_fallback_rejects_unknown_role_and_empty_attempt_id(self):
        with self.assertRaises(ProfilingError):
            plan_fallback(
                "FREE", "security", "timeout", CONFIG,
                free_runtime_all_verified(), "attempt-1",
            )
        with self.assertRaises(ProfilingError):
            plan_fallback(
                "FREE", "lead", "timeout", CONFIG,
                free_runtime_all_verified(), " ",
            )


class BudgetTests(unittest.TestCase):
    def test_warn_at_70_and_stop_at_100_pure_arithmetic(self):
        limits = BudgetLimits(per_call_limit=10.0)
        ok = evaluate_budget(6.9, limits, scope="call")
        self.assertIs(ok.within_budget, True)
        self.assertEqual(ok.status, "WITHIN_BUDGET")
        self.assertIs(ok.enforced, False)
        self.assertAlmostEqual(ok.ratio, 0.69)

        warn = evaluate_budget(7.0, limits, scope="call")
        self.assertIs(warn.within_budget, True)
        self.assertEqual(warn.status, "WARN_THRESHOLD_REACHED")
        self.assertAlmostEqual(warn.ratio, 0.7)
        self.assertIs(warn.enforced, False)
        self.assertTrue(is_within_budget(7.0, limits))

        stop = evaluate_budget(10.0, limits, scope="call")
        self.assertIs(stop.within_budget, False)
        self.assertEqual(stop.status, "STOP_THRESHOLD_REACHED")
        self.assertAlmostEqual(stop.ratio, 1.0)
        self.assertFalse(is_within_budget(10.0, limits))

        exceeded = evaluate_budget(10.01, limits, scope="call")
        self.assertIs(exceeded.within_budget, False)
        self.assertEqual(exceeded.status, "STOP_THRESHOLD_REACHED")
        self.assertFalse(is_within_budget(10.01, limits))

    def test_scope_limits_and_accumulated_cost(self):
        limits = BudgetLimits(
            per_call_limit=2.0,
            per_task_limit=10.0,
            per_team_limit=100.0,
        )
        self.assertTrue(is_within_budget(1.0, limits, scope="call"))
        self.assertTrue(is_within_budget(9.0, limits, scope="task"))
        self.assertFalse(is_within_budget(10.0, limits, scope="task"))
        self.assertTrue(is_within_budget(50.0, limits, scope="team"))
        self.assertEqual(
            evaluate_budget(
                5.0, limits, scope="task", accumulated_cost=5.0
            ).status,
            "STOP_THRESHOLD_REACHED",
        )

    def test_unknown_price_and_unset_or_invalid_limits_block(self):
        limits = BudgetLimits(per_call_limit=10.0)
        unknown = evaluate_budget(None, limits, scope="call")
        self.assertIs(unknown.within_budget, False)
        self.assertEqual(unknown.status, "UNKNOWN_PRICE_BLOCKED")
        self.assertFalse(is_within_budget(None, limits))
        self.assertFalse(is_within_budget("0.5", limits))
        self.assertFalse(is_within_budget(True, limits))
        self.assertFalse(is_within_budget(-1.0, limits))

        unset = evaluate_budget(1.0, BudgetLimits(), scope="call")
        self.assertIs(unset.within_budget, False)
        self.assertEqual(unset.status, "LIMIT_UNSET_BLOCKED")
        self.assertFalse(is_within_budget(1.0, BudgetLimits()))

        invalid_limit = evaluate_budget(
            1.0, BudgetLimits(per_call_limit=0), scope="call"
        )
        self.assertIs(invalid_limit.within_budget, False)
        self.assertEqual(invalid_limit.status, "INVALID_LIMIT_BLOCKED")

    def test_budget_and_audit_records_have_tracking_fields(self):
        attempt = AttemptRecord(
            attempt_id="attempt-1",
            role="lead",
            provider="opencode",
            model="opencode/deepseek-v4.1-flash-free",
            timestamp="2026-12-17T00:00:00Z",
            result="PLAN_ONLY",
            actual_cost=None,
            fallback_reason=None,
        )
        self.assertEqual(attempt.attempt_id, "attempt-1")
        self.assertEqual(attempt.role, "lead")
        self.assertEqual(attempt.provider, "opencode")
        self.assertEqual(attempt.model, "opencode/deepseek-v4.1-flash-free")
        self.assertIsNone(attempt.actual_cost)
        self.assertIsNone(attempt.fallback_reason)
        self.assertEqual(attempt.timestamp, "2026-12-17T00:00:00Z")
        self.assertEqual(attempt.result, "PLAN_ONLY")

        decision = plan_fallback(
            "FREE", "lead", "timeout", CONFIG,
            free_runtime_all_verified(), "attempt-2",
        )
        record = decision["record"]
        self.assertIsInstance(record, FallbackRecord)
        self.assertIsNone(record.actual_cost)
        self.assertEqual(record.result, "PLAN_ONLY")


class LevelIndependenceTests(unittest.TestCase):
    def test_profiles_do_not_change_complexity_levels_or_level_roles(self):
        tasks = {
            1: "Сделай краткое резюме",
            2: "Исправь функцию и добавь тест",
            3: "Исправь API интеграцию и тест",
            4: "Сделай архитектурный рефакторинг API",
            5: "Подготовь многоэтапную архитектурную дорожную карту",
            6: "Подготовь план production релиза",
        }
        config_without_profiles = {
            key: value for key, value in CONFIG.items() if key != "team_profiles"
        }
        runtime = free_runtime_all_verified()
        for expected_level, task in tasks.items():
            baseline = classify_task(task, CONFIG)
            self.assertEqual(baseline.level, expected_level)
            without_profiles = classify_task(task, config_without_profiles)
            self.assertEqual(without_profiles.level, expected_level)
            self.assertEqual(
                baseline.level_name,
                CONFIG["levels"][str(expected_level)]["name"],
            )
            expected_roles = roles_for_level(expected_level, CONFIG)
            for profile_name in PROFILE_NAMES:
                route = build_profile_route(
                    profile_name, task, CONFIG, runtime
                )
                self.assertEqual(route["level"], expected_level)
                self.assertEqual(route["level_name"], baseline.name)
                self.assertEqual(
                    [item["role"] for item in route["roles"]],
                    list(expected_roles),
                )
                self.assertIs(route["execution_authorized"], False)
                self.assertIs(route["paid_inference_authorized"], False)
                self.assertEqual(route["execution_status"], "PLAN_ONLY")

    def test_unmapped_level_roles_are_explicit_and_not_authorized(self):
        route = build_profile_route(
            "FREE", "Подготовь план production релиза", CONFIG,
            free_runtime_all_verified(),
        )
        self.assertEqual(route["level"], 6)
        self.assertIn("security", route["unmapped_roles"])
        self.assertIn("devops", route["unmapped_roles"])
        self.assertIn("project_manager", route["unmapped_roles"])
        for item in route["roles"]:
            if item["role"] in route["unmapped_roles"]:
                self.assertIsNone(item["model_id"])
                self.assertEqual(
                    item["pricing_status"], "unmapped_role_not_authorized"
                )
                self.assertIs(item["execution_authorized"], False)

    def test_build_profile_route_declares_no_runtime_enforcement(self):
        route = build_profile_route(
            "ECONOMY", "Исправь функцию", CONFIG, free_runtime_all_verified()
        )
        self.assertEqual(
            route["budget_and_fallback_enforcement"],
            DECLARATIVE_ENFORCEMENT_STATUS,
        )
        self.assertIs(route["execution_authorized"], False)
        self.assertIs(route["paid_inference_authorized"], False)


if __name__ == "__main__":
    unittest.main()
