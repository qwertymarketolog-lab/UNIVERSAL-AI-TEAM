import tempfile
import unittest
from pathlib import Path

from integrations.registry_core import AdapterLoader, IntegrationRegistry, IntegrationRecord, OperationResult, RegistryStore
from integrations.registry_core.mock_adapter import MockAdapter


class RegistryCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = RegistryStore(Path(self.temp.name) / "registry.sqlite3")
        self.loader = AdapterLoader()
        self.adapter = MockAdapter()
        self.loader.register(self.adapter)
        self.registry = IntegrationRegistry(self.store, self.loader)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_discovery_persists_record_and_is_repeatable(self):
        first = self.registry.discover("adapter.mock")
        second = self.registry.discover("adapter.mock")
        self.assertEqual(first[0].id, "mock.local")
        self.assertEqual(second, first)
        self.assertEqual(self.registry.get("mock.local").install_state, "installed")
        discovery_ops = [op for op in self.store.list_operations() if op["action"] == "discover"]
        self.assertEqual(len(discovery_ops), 2)
        self.assertIsNone(discovery_ops[0]["integration_id"])

    def test_discovery_can_be_empty_without_deleting_existing_records(self):
        self.registry.discover("adapter.mock")
        self.assertEqual(self.registry.discover("adapter.mock", {"enabled": False}), ())
        self.assertIsNotNone(self.registry.get("mock.local"))

    def test_lifecycle_updates_only_after_verified_success(self):
        self.registry.discover("adapter.mock")
        started = self.registry.start("mock.local", actor="test")
        self.assertEqual(started.status, "success")
        self.assertEqual(self.registry.get("mock.local").runtime_state, "running")
        stopped = self.registry.stop("mock.local", actor="test")
        self.assertEqual(stopped.status, "success")
        self.assertEqual(self.registry.get("mock.local").runtime_state, "stopped")
        self.assertEqual(len(self.store.list_operations("mock.local")), 2)

    def test_invalid_transition_is_journaled_and_does_not_change_state(self):
        self.registry.discover("adapter.mock")
        result = self.registry.stop("mock.local", actor="test")
        self.assertEqual(result.status, "error")
        self.assertEqual(self.registry.get("mock.local").runtime_state, "stopped")
        self.assertEqual(self.store.list_operations("mock.local")[0]["action"], "stop")

    def test_health_failure_does_not_overwrite_last_known_health(self):
        self.registry.discover("adapter.mock")
        self.assertEqual(self.registry.health_check("mock.local").status, "success")
        self.adapter.fail_health = True
        result = self.registry.health_check("mock.local")
        self.assertEqual(result.status, "error")
        failed_record = self.registry.get("mock.local")
        self.assertEqual(failed_record.health_state, "unknown")
        self.assertEqual(failed_record.connection_state, "unknown")
        self.assertEqual(failed_record.last_error, "mock health failure")
        self.assertEqual(len(self.store.list_operations("mock.local")), 2)

    def test_adapter_loader_rejects_duplicate_ids(self):
        with self.assertRaises(ValueError):
            self.loader.register(MockAdapter())

    def test_failed_start_does_not_mark_integration_running(self):
        self.registry.discover("adapter.mock")
        self.adapter.fail_start = True
        result = self.registry.start("mock.local", actor="test")
        self.assertEqual(result.status, "error")
        failed_record = self.registry.get("mock.local")
        self.assertEqual(failed_record.runtime_state, "stopped")
        self.assertEqual(failed_record.last_error, "mock start failure")

    def test_adapter_without_lifecycle_capability_is_not_called(self):
        record = IntegrationRecord(
            id="mock.no-lifecycle", type="application", display_name="No Lifecycle",
            adapter_id="adapter.mock", adapter_version="1.0.0", runtime_state="stopped",
            capabilities=("logs.read",),
        )
        self.registry.register(record)
        result = self.registry.start(record.id, actor="test")
        self.assertEqual(result.status, "unsupported")
        self.assertNotIn(record.id, self.adapter.running)

    def test_discovery_rejects_adapter_identity_mismatch(self):
        class BadAdapter(MockAdapter):
            def detect(self, context):
                record = super().detect(context)[0]
                return [IntegrationRecord(
                    id=record.id, type=record.type, display_name=record.display_name,
                    adapter_id="adapter.other", adapter_version=record.adapter_version,
                )]
        loader = AdapterLoader()
        loader.register(BadAdapter())
        registry = IntegrationRegistry(self.store, loader)
        with self.assertRaises(ValueError):
            registry.discover("adapter.mock")

    def test_record_rejects_unknown_state(self):
        with self.assertRaises(ValueError):
            IntegrationRecord("x", "application", "X", "adapter.mock", "1.0.0", runtime_state="started")

    def test_store_persists_across_reopen(self):
        self.registry.discover("adapter.mock")
        db_path = Path(self.temp.name) / "registry.sqlite3"
        self.store.close()
        reopened = RegistryStore(db_path)
        try:
            self.assertEqual(reopened.get("mock.local").display_name, "Mock Integration")
        finally:
            reopened.close()


    def test_discovery_is_atomic_when_later_record_has_foreign_owner(self):
        self.registry.discover("adapter.mock")

        class CollisionAdapter(MockAdapter):
            adapter_id = "adapter.collision"

            def detect(self, context):
                return [
                    IntegrationRecord(
                        id="new.before.collision", type="application", display_name="New",
                        adapter_id=self.adapter_id, adapter_version=self.adapter_version,
                    ),
                    IntegrationRecord(
                        id="mock.local", type="application", display_name="Hijack",
                        adapter_id=self.adapter_id, adapter_version=self.adapter_version,
                    ),
                ]

        collision = CollisionAdapter()
        self.loader.register(collision)
        with self.assertRaises(ValueError):
            self.registry.discover(collision.adapter_id)

        self.assertIsNone(self.store.get("new.before.collision"))
        self.assertEqual(self.registry.get("mock.local").adapter_id, "adapter.mock")
        discovery_ops = [
            op for op in self.store.list_operations()
            if op["action"] == "discover"
        ]
        self.assertEqual(discovery_ops[-1]["result"]["status"], "error")

    def test_register_cannot_replace_another_adapters_record(self):
        class OtherAdapter(MockAdapter):
            adapter_id = "adapter.other"

        self.loader.register(OtherAdapter())
        self.registry.discover("adapter.mock")
        foreign = IntegrationRecord(
            id="mock.local", type="application", display_name="Replacement",
            adapter_id="adapter.other", adapter_version="1.0.0",
        )
        with self.assertRaises(ValueError):
            self.registry.register(foreign)
        self.assertEqual(self.registry.get("mock.local").display_name, "Mock Integration")
        self.assertEqual(self.registry.get("mock.local").adapter_id, "adapter.mock")

    def test_health_check_rejects_malformed_adapter_data_and_invalidates_stale_state(self):
        class MalformedHealthAdapter(MockAdapter):
            def __init__(self):
                super().__init__()
                self.response_data = {
                    "health_state": "healthy",
                    "connection_state": "connected",
                }
                self.calls = 0

            def health_check(self, integration_id):
                self.calls += 1
                return OperationResult(
                    "success", f"malformed-health-{self.calls}", data=self.response_data
                )

        adapter = MalformedHealthAdapter()
        loader = AdapterLoader()
        loader.register(adapter)
        registry = IntegrationRegistry(self.store, loader)
        registry.discover(adapter.adapter_id)
        self.assertEqual(registry.health_check("mock.local").status, "success")
        self.assertEqual(registry.get("mock.local").health_state, "healthy")

        malformed_payloads = (
            None,
            [],
            {"health_state": []},
            {"connection_state": []},
        )
        for payload in malformed_payloads:
            with self.subTest(payload=payload):
                adapter.response_data = payload
                result = registry.health_check("mock.local")
                self.assertEqual(result.status, "error")
                record = registry.get("mock.local")
                self.assertEqual(record.health_state, "unknown")
                self.assertEqual(record.connection_state, "unknown")
                self.assertTrue(record.last_error)

    def test_duplicate_operation_id_does_not_commit_health_state(self):
        self.registry.discover("adapter.mock")
        self.store.record_operation(
            None, "seed", "test", OperationResult("success", "reused-operation")
        )

        class ReusedOperationAdapter(MockAdapter):
            def health_check(self, integration_id):
                return OperationResult(
                    "success", "reused-operation",
                    data={"health_state": "healthy", "connection_state": "connected"},
                )

        self.loader = AdapterLoader()
        self.loader.register(ReusedOperationAdapter())
        self.registry = IntegrationRegistry(self.store, self.loader)
        result = self.registry.health_check("mock.local", actor="test")
        self.assertEqual(result.status, "error")
        self.assertIn("operation_id", result.error)
        record = self.registry.get("mock.local")
        self.assertEqual(record.health_state, "unknown")
        self.assertEqual(record.connection_state, "unknown")
        self.assertEqual(self.store.list_operations("mock.local")[-1]["result"]["status"], "error")

if __name__ == "__main__":
    unittest.main()
