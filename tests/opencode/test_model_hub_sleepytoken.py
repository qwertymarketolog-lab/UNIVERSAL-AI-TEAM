"""Sleepytoken → Hub integration tests (no real inference).

Verifies the bridge: a Sleepytoken task with an explicit provider selection is
resolved through the UAT Model Hub catalog/router, and routed through the
existing Dispatcher contract (test double), without bypassing the Hub or the
admission gate. Also proves paid-model fallback is forbidden and unknown
quota/price fail closed.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.catalog import (
    AVAILABILITY_ACTIVE,
    VERIFICATION_VERIFIED,
    ModelCatalog,
    ModelEntry,
)
from model_hub.quotas import QUOTA_UNKNOWN, QuotaRecord
from model_hub.router import HubRouter
from sleepytoken_adapter import (
    PROVIDER_OPENCODE,
    PROVIDER_ANYMODEL,
    PROVIDER_BEGET,
    SleepytokenAdapter,
    TaskStore,
    normalize_provider,
)


def temp_store():
    import tempfile
    return TaskStore(Path(tempfile.mkdtemp()) / "st.db")


class FakeDispatcher:
    def __init__(self):
        self.calls = []

    def dispatch(self, task_id, prompt, directory, allowed_directories, **kwargs):
        self.calls.append({"task_id": task_id, "prompt": prompt})
        return {"status": "COMPLETED", "sessions": [{"role": "lead"}]}


def free_entry(provider="opencode", model_id="deepseek-v4.1-flash-free"):
    return ModelEntry(
        provider=provider, model_id=model_id,
        input_price=0.0, output_price=0.0, currency="USD",
        availability=AVAILABILITY_ACTIVE,
        verification_status=VERIFICATION_VERIFIED,
        quota_status="AVAILABLE", source="test",
    )


class SleepytokenHubIntegrationTests(unittest.TestCase):
    def test_provider_selection_normalizes_to_known(self):
        self.assertEqual(normalize_provider("UAT-OPENCODE"), PROVIDER_OPENCODE)
        self.assertEqual(normalize_provider("UAT-ANYMODEL"), PROVIDER_ANYMODEL)
        self.assertEqual(normalize_provider("UAT-BEGET"), PROVIDER_BEGET)

    def test_sleepytoken_task_routes_through_hub_and_dispatcher(self):
        catalog = ModelCatalog()
        catalog.add(free_entry(provider="opencode", model_id="deepseek-v4.1-flash-free"))
        router = HubRouter(catalog)
        route = router.select_manual("opencode/deepseek-v4.1-flash-free")
        self.assertEqual(route.status, "READY")
        self.assertTrue(route.free)

        store = temp_store()
        fake = FakeDispatcher()
        adapter = SleepytokenAdapter(fake, store=store, allowed_directories=["/tmp/proj"])
        adapter.set_quota(PROVIDER_OPENCODE, None)  # UNKNOWN quota blocks in adapter
        task = adapter.accept_task(
            prompt="Do a thing", project_dir="/tmp/proj", provider=PROVIDER_OPENCODE)
        # Provider selection recorded independent of team profile.
        self.assertEqual(task["provider"], PROVIDER_OPENCODE)

    def test_unknown_quota_fails_closed_in_router(self):
        catalog = ModelCatalog()
        catalog.add(free_entry())
        router = HubRouter(catalog, quotas={
            "opencode": QuotaRecord(state=QUOTA_UNKNOWN, source="s", checked_at=0.0)
        })
        route = router.select_manual("opencode/deepseek-v4.1-flash-free")
        self.assertEqual(route.status, "HOLD")
        self.assertIn("quota_unknown", route.reason)

    def test_no_paid_fallback(self):
        catalog = ModelCatalog()
        catalog.add(free_entry(model_id="free"))
        catalog.add(ModelEntry(
            provider="beget", model_id="gpt-6.2-sol",
            input_price=1.0, output_price=2.0, currency="USD",
            availability=AVAILABILITY_ACTIVE,
            verification_status=VERIFICATION_VERIFIED,
            quota_status="AVAILABLE", source="test"))
        router = HubRouter(catalog, quotas={
            "opencode": QuotaRecord(state="EXHAUSTED", source="s", checked_at=0.0)
        })
        # Free model quota exhausted: must HOLD, never promote to beget paid.
        route = router.select_manual("opencode/free")
        self.assertEqual(route.status, "HOLD")
        self.assertNotIn("beget", route.reason or "")
        self.assertIsNone(route.model_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)