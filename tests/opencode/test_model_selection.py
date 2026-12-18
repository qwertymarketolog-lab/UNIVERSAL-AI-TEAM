import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_selection import (
    ModelRuntime, RoutingError, build_team_route, classify_task,
    roles_for_level, select_model,
)


CONFIG = json.loads((ROOT / "config" / "model-routing.json").read_text(encoding="utf-8"))


def free_runtime():
    ids = {
        model for candidates in CONFIG["role_candidates"].values()
        for model in candidates if model.startswith("opencode/")
    }
    return {model: ModelRuntime(active=True, pricing_status="verified_free",
                                capabilities=frozenset({"text", "tools"}))
            for model in ids}


class ComplexityRoutingTests(unittest.TestCase):
    def test_six_levels_have_role_sets(self):
        for level in range(1, 7):
            self.assertTrue(roles_for_level(level, CONFIG))

    def test_simple_defaults_to_level_one(self):
        self.assertEqual(1, classify_task("Сделай краткое резюме", CONFIG).level)

    def test_standard_code_task(self):
        self.assertEqual(2, classify_task("Исправь функцию и добавь тест", CONFIG).level)

    def test_advanced_integration_beats_standard(self):
        result = classify_task("Исправь API интеграцию и тест", CONFIG)
        self.assertEqual(3, result.level)

    def test_expert_beats_advanced(self):
        result = classify_task("Сделай архитектурный рефакторинг API", CONFIG)
        self.assertEqual(4, result.level)

    def test_strategic_beats_expert(self):
        result = classify_task("Подготовь многоэтапную архитектурную дорожную карту", CONFIG)
        self.assertEqual(5, result.level)

    def test_critical_keyword_forces_level_six(self):
        self.assertEqual(6, classify_task("Подготовь план production релиза", CONFIG).level)

    def test_explicit_critical_flags_force_level_six(self):
        self.assertEqual(6, classify_task(
            "Простая задача", CONFIG, financial_impact=True
        ).level)

    def test_empty_task_rejected(self):
        with self.assertRaises(RoutingError):
            classify_task(" ", CONFIG)


class ModelSelectionTests(unittest.TestCase):
    def test_selects_first_active_verified_free_candidate(self):
        runtime = free_runtime()
        choice = select_model("lead", 1, CONFIG, runtime)
        self.assertEqual("opencode/deepseek-v4.1-flash-free", choice.model_id)

    def test_unknown_model_is_never_selected(self):
        with self.assertRaises(RoutingError):
            select_model("lead", 1, CONFIG, {})

    def test_inactive_candidate_is_skipped(self):
        runtime = free_runtime()
        first = CONFIG["role_candidates"]["lead"][0]
        runtime[first] = ModelRuntime(active=False, pricing_status="verified_free")
        # With the only -free lead candidate inactive, the canonical gate must
        # fail closed rather than fall back to big-pickle (no -free suffix) or
        # any beget/* paid model.
        with self.assertRaises(RoutingError):
            select_model("lead", 1, CONFIG, runtime)

    def test_paid_candidate_denied_by_default(self):
        paid = "beget/gpt-6.2-astra"
        runtime = {paid: ModelRuntime(active=True, pricing_status="verified_paid")}
        with self.assertRaises(RoutingError):
            select_model("lead", 1, CONFIG, runtime)

    def test_sol_62_lead_target_is_declared_but_paid_and_denied(self):
        sol = "beget/gpt-6.2-sol"
        runtime = {sol: ModelRuntime(active=True, pricing_status="verified_paid")}
        with self.assertRaises(RoutingError):
            select_model("lead", 6, CONFIG, runtime)

    def test_unknown_pricing_denied(self):
        # A model without a -free suffix and not in the allowlist is denied
        # even if the caller-supplied runtime claims verified_free: the
        # canonical gate derives free-ness from the model ID, not the
        # caller's pricing_status attestation.
        model = "opencode/big-pickle"
        runtime = {model: ModelRuntime(active=True, pricing_status="verified_free")}
        with self.assertRaises(RoutingError):
            select_model("lead", 1, CONFIG, runtime)

    def test_required_capabilities_enforced(self):
        model = CONFIG["role_candidates"]["lead"][0]
        runtime = {model: ModelRuntime(active=True, pricing_status="verified_free",
                                       capabilities=frozenset({"text"}))}
        with self.assertRaises(RoutingError):
            select_model("lead", 1, CONFIG, runtime,
                         required_capabilities=frozenset({"tools"}))

    def test_critical_level_requires_critical_team_roles(self):
        roles = roles_for_level(6, CONFIG)
        self.assertIn("security", roles)
        self.assertIn("devops", roles)
        self.assertIn("auditor", roles)

    def test_route_is_plan_only_and_uses_level_roles(self):
        route = build_team_route("Исправь функцию", CONFIG, free_runtime())
        self.assertEqual(2, route["level"])
        self.assertEqual(["lead", "coder", "qa"],
                         [item["role"] for item in route["roles"]])
        self.assertFalse(route["execution_authorized"])
        self.assertFalse(route["paid_inference_authorized"])


if __name__ == "__main__":
    unittest.main()
