"""Installer tests for the prompt-only OpenCode budget fallback agent."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "apply-opencode-budget-fallback-agent.py"
SPEC = importlib.util.spec_from_file_location("budget_fallback_installer", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BudgetFallbackInstallerTests(unittest.TestCase):
    def test_merge_preserves_existing_config_and_adds_no_tools_agent(self):
        original = {"model": "opencode/deepseek-v4.1-flash-free", "agent": {"lead": {"mode": "primary"}}}
        merged = MODULE.merge(original)
        self.assertEqual(merged["model"], original["model"])
        self.assertEqual(merged["agent"]["lead"], original["agent"]["lead"])
        agent = merged["agent"][MODULE.AGENT_NAME]
        self.assertEqual(agent["mode"], "primary")
        self.assertEqual(agent["permission"]["*"], "deny")
        self.assertEqual(agent["permission"]["bash"]["*"], "deny")
        self.assertEqual(agent["permission"]["task"], "deny")

    def test_merge_is_idempotent_for_exact_agent(self):
        once = MODULE.merge({"agent": {}})
        twice = MODULE.merge(once)
        self.assertIs(twice, once)

    def test_merge_refuses_to_overwrite_existing_agent(self):
        with self.assertRaises(ValueError):
            MODULE.merge({"agent": {MODULE.AGENT_NAME: {"model": "other/model"}}})


if __name__ == "__main__":
    unittest.main(verbosity=2)
