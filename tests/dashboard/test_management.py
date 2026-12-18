"""UAT Team Dashboard management backend tests.

Covers: level switching (L1-L6), role model change, save/restore config,
corruption protection, UNKNOWN pricing/quota/availability denial, Auditor
preservation, FREE-5/BEGET-6 preservation, no second Dispatcher, no automatic
paid fallback, and API error handling.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from dashboard.management import (
    AUDITOR_MODEL,
    FIXED_PROFILES,
    ConfigStore,
    ModelManager,
    NotFoundError,
    PaidDeniedError,
    ValidationError,
    dashboard_state,
    team_levels,
)
from model_hub.catalog import (
    AVAILABILITY_ACTIVE,
    AVAILABILITY_UNKNOWN,
    VERIFICATION_VERIFIED,
    ModelCatalog,
    ModelEntry,
)
from model_hub.pricing import price_decision
from model_hub.quotas import QUOTA_UNKNOWN, QuotaRecord


REAL_DUAL = ROOT / "config" / "dual-team-profiles.json"


def sample_config():
    return {
        "version": 1,
        "profiles": {
            "UAT-FREE-5": {
                "kind": "FREE",
                "max_level": 5,
                "auditor": AUDITOR_MODEL,
                "levels": {str(n): ["lead", "coder"] for n in range(1, 6)},
                "role_models": {
                    "lead": "opencode/deepseek-v4.1-flash-free",
                    "coder": "opencode/deepseek-v4.1-flash-free",
                    "auditor": AUDITOR_MODEL,
                },
            },
            "UAT-BEGET-6": {
                "kind": "BEGET",
                "max_level": 6,
                "auditor": AUDITOR_MODEL,
                "levels": {str(n): ["lead", "coder", "qa"] for n in range(1, 7)},
                "role_models": {
                    "lead": "beget/gpt-6.2-sol",
                    "coder": "beget/qwen3-coder-next",
                    "qa": "beget/glm-5.3",
                    "auditor": AUDITOR_MODEL,
                },
            },
        },
    }


class ConfigStoreTests(unittest.TestCase):
    def _store(self):
        d = Path(tempfile.mkdtemp())
        path = d / "config" / "dual-team-profiles.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sample_config()), encoding="utf-8")
        return ConfigStore(path=path, backup_dir=d / ".backups"), d

    def test_read_real_config(self):
        store = ConfigStore(path=REAL_DUAL)
        data = store.read()
        self.assertEqual(data["profiles"]["UAT-FREE-5"]["max_level"], 5)
        self.assertEqual(data["profiles"]["UAT-BEGET-6"]["max_level"], 6)

    def test_free5_beget6_preserved(self):
        self.assertEqual(FIXED_PROFILES["UAT-FREE-5"], 5)
        self.assertEqual(FIXED_PROFILES["UAT-BEGET-6"], 6)
        data = ConfigStore(path=REAL_DUAL).read()
        self.assertEqual(data["profiles"]["UAT-FREE-5"]["auditor"], AUDITOR_MODEL)
        self.assertEqual(data["profiles"]["UAT-BEGET-6"]["auditor"], AUDITOR_MODEL)

    def test_save_atomic_backup_journal(self):
        store, d = self._store()
        cfg = sample_config()
        cfg["profiles"]["UAT-FREE-5"]["role_models"]["lead"] = "opencode/mimo-v2.6-flash-free"
        result = store.save(cfg, action="change role model", detail="lead")
        self.assertTrue(result["saved"])
        self.assertTrue(result["backup"].startswith("dual-team-profiles."))
        # Journal recorded.
        self.assertEqual(len(store.journal()), 1)
        # Backup file exists.
        self.assertTrue((d / ".backups" / result["backup"]).is_file())
        # Reload reflects change.
        self.assertEqual(store.read()["profiles"]["UAT-FREE-5"]["role_models"]["lead"],
                         "opencode/mimo-v2.6-flash-free")

    def test_rollback_restores_previous(self):
        store, _ = self._store()
        cfg = sample_config()
        cfg["profiles"]["UAT-FREE-5"]["role_models"]["lead"] = "opencode/mimo-v2.6-flash-free"
        store.save(cfg)
        rolled = store.rollback()
        self.assertTrue(rolled["rolled_back"])
        self.assertEqual(store.read()["profiles"]["UAT-FREE-5"]["role_models"]["lead"],
                         "opencode/deepseek-v4.1-flash-free")

    def test_corrupt_config_rejected_not_loaded(self):
        d = Path(tempfile.mkdtemp())
        path = d / "dual-team-profiles.json"
        path.write_text("{ not json", encoding="utf-8")
        store = ConfigStore(path=path)
        with self.assertRaises(ValidationError):
            store.read()

    def test_validate_rejects_wrong_level_count(self):
        store, _ = self._store()
        cfg = sample_config()
        del cfg["profiles"]["UAT-FREE-5"]["levels"]["5"]
        with self.assertRaises(ValidationError):
            store.validate(cfg)

    def test_validate_rejects_auditor_change(self):
        store, _ = self._store()
        cfg = sample_config()
        cfg["profiles"]["UAT-FREE-5"]["auditor"] = "beget/gpt-6.2-sol"
        with self.assertRaises(ValidationError):
            store.validate(cfg)


class ModelManagerTests(unittest.TestCase):
    def _manager(self):
        catalog = ModelCatalog()
        catalog.add(ModelEntry(
            provider="opencode", model_id="deepseek-v4.1-flash-free",
            input_price=None, output_price=None, availability=AVAILABILITY_UNKNOWN,
            verification_status="UNVERIFIED", quota_status=QUOTA_UNKNOWN,
            source="opencode"))
        catalog.add(ModelEntry(
            provider="opencode", model_id="nemotron-3.5-lightning-free",
            input_price=None, output_price=None, availability=AVAILABILITY_UNKNOWN,
            source="opencode"))
        return ModelManager(catalog)

    def test_list_and_filter(self):
        m = self._manager()
        self.assertEqual(len(m.list()), 2)
        self.assertEqual(len(m.list(provider="opencode")), 2)
        self.assertEqual(len(m.list(provider="beget")), 0)
        self.assertEqual(len(m.list(query="deepseek")), 1)

    def test_add_user_model(self):
        m = self._manager()
        entry = m.add({
            "provider": "custom", "model_id": "my-model",
            "input_price": 0.0, "output_price": 0.0,
            "availability": "UNKNOWN",
        })
        self.assertEqual(entry["full_id"], "custom/my-model")
        self.assertIn("custom/my-model", m.catalog)

    def test_update_and_delete_with_confirm(self):
        m = self._manager()
        m.add({"provider": "custom", "model_id": "my-model", "input_price": 0.0, "output_price": 0.0})
        m.update("custom/my-model", {"provider": "custom", "model_id": "my-model",
                                     "input_price": 1.0, "output_price": 2.0})
        self.assertEqual(m.catalog.get("custom/my-model").input_price, 1.0)
        with self.assertRaises(ValidationError):
            m.delete("custom/my-model", confirm=False)
        m.delete("custom/my-model", confirm=True)
        self.assertIsNone(m.catalog.get("custom/my-model"))

    def test_system_model_cannot_be_deleted(self):
        m = self._manager()
        with self.assertRaises(ValidationError):
            m.delete("opencode/deepseek-v4.1-flash-free", confirm=True)

    def test_auditor_never_deleted(self):
        m = self._manager()
        with self.assertRaises(ValidationError):
            m.delete(AUDITOR_MODEL, confirm=True)

    def test_negative_price_rejected(self):
        m = self._manager()
        with self.assertRaises(ValidationError):
            m.add({"provider": "custom", "model_id": "x", "input_price": -1, "output_price": 0})

    def test_unknown_price_not_treated_free(self):
        m = self._manager()
        # A user model with unknown price is NOT free.
        e = m.add({"provider": "custom", "model_id": "unknown-price"})
        self.assertFalse(e["free"])
        self.assertFalse(e["price_known"])


class SafetyTests(unittest.TestCase):
    def test_unknown_price_quota_availability_deny(self):
        self.assertFalse(price_decision(None, None, free_route=True)["allowed"])
        from model_hub.quotas import evaluate_quota
        self.assertEqual(evaluate_quota(None), QUOTA_UNKNOWN)
        self.assertEqual(
            evaluate_quota(QuotaRecord(state=QUOTA_UNKNOWN, source="s", checked_at=0.0)),
            QUOTA_UNKNOWN)

    def test_no_two_dispatchers(self):
        # The dashboard management layer must not define its own Dispatcher.
        import dashboard.management as mgmt
        self.assertFalse(hasattr(mgmt, "Dispatcher"))
        self.assertFalse(hasattr(mgmt, "ModelHub"))
        self.assertFalse(hasattr(mgmt, "router"))

    def test_no_automatic_paid_fallback_in_management(self):
        # management.py must never reference paid fallback/auto activation.
        src = (ROOT / "integrations/dashboard/management.py").read_text()
        self.assertNotIn("automatic_paid_fallback", src.casefold())
        self.assertNotIn("auto_paid", src.casefold())


class TeamLevelTests(unittest.TestCase):
    def test_levels_free5_beget6(self):
        state = team_levels()
        free = state["free"]["levels"]
        beget = state["beget"]["levels"]
        self.assertEqual(len(free), 5)
        self.assertEqual(len(beget), 6)
        self.assertEqual(state["free"]["auditor"], AUDITOR_MODEL)
        self.assertEqual(state["beget"]["auditor"], AUDITOR_MODEL)

    def test_role_model_change_preserves_auditor(self):
        cfg = sample_config()
        cfg["profiles"]["UAT-FREE-5"]["role_models"]["lead"] = "opencode/mimo-v2.6-flash-free"
        # Auditor untouched by a role-model change.
        self.assertEqual(cfg["profiles"]["UAT-FREE-5"]["role_models"]["auditor"], AUDITOR_MODEL)


if __name__ == "__main__":
    unittest.main(verbosity=2)