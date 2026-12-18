import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "apply-opencode-autonomous-worker-profile.py"
SPEC = importlib.util.spec_from_file_location("uat_profile_installer", SCRIPT)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class ProfileInstallerTests(unittest.TestCase):
    def test_profile_is_valid_and_all_agents_are_free(self):
        profile = installer.read_profile(installer.DEFAULT_PROFILE)
        self.assertIn("uat-autonomous-lead", profile["agent"])
        self.assertIn("uat-autonomous-coder", profile["agent"])
        for agent in profile["agent"].values():
            self.assertTrue(agent["model"].startswith("opencode/"))
            self.assertTrue(agent["model"].endswith("-free"))
            self.assertEqual(agent["permission"]["question"], "deny")
            self.assertEqual(agent["permission"]["bash"]["*"], "deny")

    def test_merge_preserves_existing_config_and_adds_only_new_agents(self):
        profile = installer.read_profile(installer.DEFAULT_PROFILE)
        original = {"model": "opencode/deepseek-v4.1-flash-free", "agent": {"lead": {"model": "keep"}}}
        merged = installer.merge_config(original, profile)
        self.assertEqual(merged["model"], original["model"])
        self.assertEqual(merged["agent"]["lead"], {"model": "keep"})
        self.assertIn("uat-autonomous-lead", merged["agent"])
        self.assertNotIn("uat-autonomous-lead", original["agent"])

    def test_merge_refuses_to_overwrite_existing_profile(self):
        profile = installer.read_profile(installer.DEFAULT_PROFILE)
        existing = {"agent": {"uat-autonomous-lead": {"model": "custom"}}}
        with self.assertRaises(ValueError):
            installer.merge_config(existing, profile)


if __name__ == "__main__":
    unittest.main()
