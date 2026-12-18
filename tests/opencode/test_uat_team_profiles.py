import json
import tempfile
import unittest
from pathlib import Path

from scripts.install_uat_team_profiles import (
    ProfileError, build_agents, load_profiles, merge_config,
)


class UATTeamProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "routing.json"
        self.data = {
            "team_profiles": {
                profile: {
                    "lead": ("opencode/deepseek-v4.1-flash-free" if profile == "FREE" else "beget/model-lead"),
                    "architect": "opencode/deepseek-v4.1-flash-free" if profile == "FREE" else "beget/model-architect",
                    "coder": "opencode/deepseek-v4.1-flash-free" if profile == "FREE" else "beget/model-coder",
                    "qa": "opencode/deepseek-v4.1-flash-free" if profile == "FREE" else "beget/model-qa",
                    "auditor": "opencode/nemotron-3.5-lightning-free",
                    "designer": "opencode/mimo-v2.6-flash-free" if profile == "FREE" else "beget/model-designer",
                    "build": "opencode/deepseek-v4.1-flash-free" if profile == "FREE" else "beget/model-build",
                }
                for profile in ("FREE", "ECONOMY", "ARCHITECT", "DEVELOPER", "QA", "PREMIUM")
            }
        }
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_beget_is_explicit_model_hub_route_not_default_dispatcher_fallback(self):
        routing = json.loads((Path(__file__).resolve().parents[2] / "config/model-routing.json").read_text(encoding="utf-8"))
        self.assertEqual(routing["default_provider_preference"], ["opencode"])
        policy = routing["provider_policy"]
        self.assertEqual(policy["scope"], "opencode_dispatcher_free_only")
        self.assertEqual(policy["beget_execution_path"], "model_hub_only")
        self.assertTrue(policy["beget_paid_requires_explicit_approval"])
        self.assertFalse(policy["beget_automatic_paid_fallback"])
        self.assertFalse(routing["paid_models_enabled"])
        self.assertFalse(routing["automatic_paid_fallback"])

    def test_six_primary_and_42_specialists(self):
        agents = build_agents(load_profiles(self.path))
        self.assertEqual(len(agents), 48)
        self.assertEqual(sum(a["mode"] == "primary" for a in agents.values()), 6)
        self.assertEqual(sum(a["mode"] == "subagent" for a in agents.values()), 42)

    def test_all_42_role_models_match_source_and_beget_routes_via_hub(self):
        profiles = load_profiles(self.path)
        agents = build_agents(profiles)
        for profile, slug in {
            "FREE": "free", "ECONOMY": "economy", "ARCHITECT": "architect",
            "DEVELOPER": "developer", "QA": "qa", "PREMIUM": "premium",
        }.items():
            for role, source_model in self.data["team_profiles"][profile].items():
                expected = "uatmodelhub/" + source_model if source_model.startswith("beget/") else source_model
                self.assertEqual(agents[f"uat-{slug}-{role}"]["model"], expected)
            self.assertEqual(agents[f"uat-team-{slug}"]["model"], agents[f"uat-{slug}-lead"]["model"])

    def test_no_direct_beget_provider_in_agent_models(self):
        agents = build_agents(load_profiles(self.path))
        for agent in agents.values():
            self.assertFalse(agent["model"].startswith("beget/"))

    def test_auditor_is_free_and_matches_existing_policy(self):
        agents = build_agents(load_profiles(self.path))
        for slug in ("free", "economy", "architect", "developer", "qa", "premium"):
            self.assertEqual(agents[f"uat-{slug}-auditor"]["model"], "opencode/nemotron-3.5-lightning-free")

    def test_free_profile_contains_no_paid_models(self):
        agents = build_agents(load_profiles(self.path))
        for name, agent in agents.items():
            if name.startswith("uat-free-") or name == "uat-team-free":
                self.assertTrue(agent["model"].startswith("opencode/"))

    def test_all_budgets_are_documented_supported_values(self):
        from integrations.model_hub.budget import validate_limit
        for value in (30, 60, 90, 120):
            self.assertEqual(validate_limit(value), value)

    def test_invalid_budget_is_rejected(self):
        from integrations.model_hub.budget import BudgetError, validate_limit
        for value in (0, 29, 61, 121, "60", True):
            with self.assertRaises(BudgetError):
                validate_limit(value)

    def test_existing_agent_collision_refuses_without_overwrite(self):
        agents = build_agents(load_profiles(self.path))
        existing = {"agent": {"uat-team-free": {"prompt": "keep me"}}, "provider": {"x": {}}}
        with self.assertRaisesRegex(ProfileError, "refusing_to_overwrite"):
            merge_config(existing, agents)
        self.assertEqual(existing["agent"]["uat-team-free"]["prompt"], "keep me")

    def test_primary_delegates_only_to_its_own_specialists(self):
        agents = build_agents(load_profiles(self.path))
        for slug in ("free", "economy", "architect", "developer", "qa", "premium"):
            primary = agents[f"uat-team-{slug}"]
            allowed = primary["permission"]["task"]
            self.assertEqual(len(allowed), 6)
            self.assertTrue(all(k.startswith(f"uat-{slug}-") for k in allowed))
            self.assertEqual(agents[f"uat-{slug}-coder"]["permission"]["task"], "deny")

    def test_paid_agents_require_root_identity_and_plugin_resolves_parent_chain(self):
        agents = build_agents(load_profiles(self.path))
        for name, agent in agents.items():
            if agent["model"].startswith("uatmodelhub/"):
                self.assertIn("root task identity is uncertain", agent["prompt"])
        # Every child request must resolve to its top-level OpenCode session.
        # If ancestry cannot be proven, the plugin must omit the task header so
        # the paid gateway rejects the request instead of creating a child budget.
        plugin = Path(__file__).resolve().parents[2] / "integrations/opencode/plugins/uat-budget-context.ts"
        source = plugin.read_text(encoding="utf-8")
        self.assertIn("resolveRootTaskID", source)
        self.assertIn("ctx.session.get({ sessionID: current })", source)
        self.assertIn("session.parentID", source)
        self.assertIn('set("x-uat-task-id", rootTaskID)', source)
        self.assertIn('delete("x-uat-task-id")', source)
        self.assertNotIn('set("x-uat-task-id", event.sessionID)', source)
        self.assertIn("MAX_PARENT_DEPTH", source)
        self.assertIn("UAT_TASK_BUDGET_RUB ?? 60", source)
        self.assertIn("ALLOWED_BUDGETS.has(ENV_BUDGET) ? ENV_BUDGET : 60", source)


if __name__ == "__main__":
    unittest.main()
