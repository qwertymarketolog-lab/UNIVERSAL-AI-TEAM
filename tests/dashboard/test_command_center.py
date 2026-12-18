"""Command Center state-builder tests (real-data, no fabrication)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "dashboard"))

from command_center import (  # noqa: E402
    AUDITOR_MODEL,
    MODULE_IDS,
    MODULE_LABELS,
    build_command_center_state,
)


class FakeCatalog:
    def __init__(self, entries):
        self._entries = list(entries)

    def list(self):
        return list(self._entries)


def e(provider, availability="UNKNOWN"):
    return SimpleNamespace(provider=provider, availability=availability)


class CommandCenterStateTests(unittest.TestCase):
    def _state(self, **kw):
        catalog = FakeCatalog([
            e("opencode"), e("opencode"), e("beget"), e("anymodel", "ACTIVE"),
        ])
        return build_command_center_state(
            catalog=catalog,
            policy={
                "role_candidates": {"lead": ["opencode/a-free"], "coder": ["beget/x"]},
                "levels": {"1": ["lead", "coder"]},
                "paid_models_enabled": False,
                "automatic_paid_fallback": False,
                "provider_policy": {"allowed_providers": ["opencode", "anymodel"]},
                "budget": {"status": "DECLARATIVE_SCHEMA_ONLY_NOT_ENFORCED", "per_call_limit": None},
            },
            dual_profiles={
                "profiles": {
                    "UAT-FREE-5": {"max_level": 5, "levels": {"1": ["lead"]},
                                   "role_models": {"lead": "opencode/a-free"},
                                   "auditor": AUDITOR_MODEL},
                    "UAT-BEGET-6": {"max_level": 6, "levels": {"1": ["lead"]},
                                    "role_models": {"lead": "beget/x"},
                                    "auditor": AUDITOR_MODEL},
                }
            },
            **kw,
        )

    def test_all_16_modules_present(self):
        state = self._state()
        self.assertEqual(set(state.keys()), set(MODULE_IDS))
        self.assertEqual(len(MODULE_IDS), 16)

    def test_overview_read_only_and_auditor_fixed(self):
        state = self._state()
        self.assertEqual(state["overview"]["mode"], "READ_ONLY")
        self.assertFalse(state["overview"]["execution_enabled"])
        self.assertEqual(state["overview"]["auditor"], AUDITOR_MODEL)

    def test_unknown_is_not_available(self):
        state = self._state()
        self.assertEqual(state["model_ranking"]["status"], "UNKNOWN")
        self.assertEqual(state["model_ranking"]["items"], [])
        self.assertEqual(state["benchmarks"]["status"], "UNKNOWN")
        self.assertEqual(state["budget_quotas"]["quota_status"], "UNKNOWN")

    def test_team_levels_preserved(self):
        state = self._state()
        self.assertEqual(state["team_levels"]["UAT-FREE-5"]["max_level"], 5)
        self.assertEqual(state["team_levels"]["UAT-BEGET-6"]["max_level"], 6)
        self.assertEqual(state["team_levels"]["UAT-FREE-5"]["auditor"], AUDITOR_MODEL)
        self.assertEqual(state["team_levels"]["UAT-BEGET-6"]["auditor"], AUDITOR_MODEL)

    def test_model_counts_and_providers(self):
        state = self._state(providers=[{"name": "beget", "base_url": "https://api-llm.beget.com/v1", "enabled": True}])
        self.assertEqual(state["model_hub"]["model_counts"]["total"], 4)
        self.assertEqual(state["model_hub"]["model_counts"]["available"], 1)
        self.assertEqual(state["providers"]["registrations"][0]["name"], "beget")
        # no secret fields are emitted
        self.assertNotIn("api_key", state["providers"]["registrations"][0])

    def test_i18n_covers_all_modules(self):
        for lang in ("ru", "en"):
            for mid in MODULE_IDS:
                self.assertIn(mid, MODULE_LABELS[lang])


if __name__ == "__main__":
    unittest.main()
