"""Single end-to-end integration suite for the hybrid control plane.

No live GitHub calls, OpenCode sessions, provider inference or secrets are used.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))
sys.path.insert(0, str(ROOT / "integrations" / "audit-orchestrator"))

from model_selection import ModelRuntime, RoutingError, build_team_route, classify_task
from github_client import GitHubAuditClient
from schema_validation import SchemaValidationError, validate_audit_report, validate_implementation_task


CONFIG = json.loads((ROOT / "config" / "model-routing.json").read_text(encoding="utf-8"))
SHA = "a" * 40


def runtime_free_only():
    ids = {
        model for candidates in CONFIG["role_candidates"].values()
        for model in candidates if model.startswith("opencode/")
    }
    # Deliberately exclude big-pickle: its free/paid status is not verified.
    ids.discard("opencode/big-pickle")
    return {
        model: ModelRuntime(
            active=True,
            pricing_status="verified_free",
            capabilities=frozenset({"text", "tools"}),
        )
        for model in ids
    }


class HybridSystemIntegrationTests(unittest.TestCase):
    def test_all_six_complexity_levels_classify_and_select_expected_team(self):
        cases = [
            ("Сделай краткое резюме", 1),
            ("Исправь функцию и добавь тест", 2),
            ("Сделай интеграцию API", 3),
            ("Проведи архитектурный рефакторинг", 4),
            ("Подготовь многоэтапную стратегическую дорожную карту", 5),
            ("Подготовь план production релиза", 6),
        ]
        for task, expected in cases:
            with self.subTest(level=expected):
                self.assertEqual(expected, classify_task(task, CONFIG).level)

    def test_levels_one_to_four_produce_complete_free_only_plan(self):
        runtime = runtime_free_only()
        cases = [
            ("Сделай краткое резюме", 1),
            ("Исправь функцию и добавь тест", 2),
            ("Сделай интеграцию API", 3),
            ("Проведи архитектурный рефакторинг", 4),
        ]
        for task, expected in cases:
            with self.subTest(level=expected):
                plan = build_team_route(task, CONFIG, runtime)
                self.assertEqual(expected, plan["level"])
                self.assertEqual(
                    list(CONFIG["levels"][str(expected)]["roles"]),
                    [entry["role"] for entry in plan["roles"]],
                )
                self.assertTrue(all(x["pricing_status"] == "verified_free" for x in plan["roles"]))
                self.assertTrue(all(x["execution_status"] == "PLAN_ONLY" for x in plan["roles"]))
                self.assertFalse(plan["execution_authorized"])
                self.assertFalse(plan["paid_inference_authorized"])

    def test_levels_five_and_six_fail_closed_if_any_role_has_no_verified_free_model(self):
        runtime = runtime_free_only()
        for task, expected in [
            ("Подготовь многоэтапную стратегическую дорожную карту", 5),
            ("Подготовь план production релиза", 6),
        ]:
            with self.subTest(level=expected):
                with self.assertRaises(RoutingError):
                    build_team_route(task, CONFIG, runtime)

    def test_critical_risk_flag_overrides_simple_task(self):
        plan_error = None
        try:
            build_team_route(
                "Сделай краткое резюме", CONFIG, runtime_free_only(),
                critical_flags={"security_boundary_change": True},
            )
        except RoutingError as exc:
            plan_error = exc
        self.assertIsNotNone(plan_error)  # L6 is blocked by missing verified-free PM model.

    def test_sol_62_is_never_selected_as_paid_candidate(self):
        runtime = runtime_free_only()
        runtime["beget/gpt-6.2-sol"] = ModelRuntime(
            active=True, pricing_status="verified_paid",
            capabilities=frozenset({"text", "tools"}),
        )
        plan = build_team_route("Исправь функцию", CONFIG, runtime)
        self.assertNotIn("beget/gpt-6.2-sol", [x["model_id"] for x in plan["roles"]])

    def test_unknown_pricing_is_not_treated_as_free(self):
        # A non--free model is denied even if the caller labels it verified_free:
        # the canonical gate derives free-ness from the model ID, not the
        # caller's pricing_status attestation. Make the only active lead model
        # a non--free one so selection must fail closed.
        runtime = {
            "opencode/big-pickle": ModelRuntime(
                active=True, pricing_status="verified_free",
                capabilities=frozenset({"text", "tools"}),
            )
        }
        with self.assertRaises(RoutingError):
            build_team_route("Сделай краткое резюме", CONFIG, runtime)

    def test_report_schema_and_github_write_gate_in_one_flow(self):
        sent = []
        def transport(method, url, headers, body):
            sent.append((method, url, headers, body))
            return 201, {"commit": {"sha": SHA}, "content": {"sha": SHA}}

        report = {
            "schema_version": "1.0", "run_id": "INTEGRATION-001",
            "auditor": "claude", "repository": "owner/repo",
            "commit_sha": SHA, "independent_first_pass": True, "findings": [],
        }
        validated = validate_audit_report(report)
        client = GitHubAuditClient("owner", "repo", "audit/integration", "fake-test-token", transport)
        result = client.write_json(
            "audit/reports/integration.json", validated,
            message="test: integration report",
        )
        self.assertEqual("audit/reports/integration.json", result["path"])
        self.assertEqual(1, len(sent))
        self.assertNotIn("fake-test-token", repr(sent[0][3]))

    def test_invalid_report_never_reaches_github_transport(self):
        sent = []
        client = GitHubAuditClient(
            "owner", "repo", "audit/integration", "fake-token",
            lambda *args: (sent.append(args) or (201, {})),
        )
        with self.assertRaises(SchemaValidationError):
            client.write_json("audit/reports/invalid.json", {"schema_version": "1.0"},
                              message="must reject")
        self.assertEqual([], sent)

    def test_task_cannot_become_ready_without_owner_approval(self):
        task = {
            "task_id": "INTEGRATION-TASK", "status": "READY",
            "repository": "owner/repo", "base_commit_sha": SHA,
            "branch": "feat/six-level-model-routing", "approved_by_owner": False,
            "approved_finding_ids": [], "allowed_paths": ["integrations/opencode/model_selection.py"],
            "forbidden_paths": ["main", ".env"], "allowed_models": ["opencode/example-free"],
            "paid_inference": False, "automatic_paid_fallback": False,
            "acceptance_criteria": ["all tests pass"],
        }
        with self.assertRaises(SchemaValidationError):
            validate_implementation_task(task)


if __name__ == "__main__":
    unittest.main(verbosity=2)
