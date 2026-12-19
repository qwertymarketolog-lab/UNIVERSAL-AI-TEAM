import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path

from integrations.registry_core import IntegrationRecord, OperationResult, RegistryStore
from integrations.registry_core.store import OperationIdConflictError


class RegistryStoreHardeningTests(unittest.TestCase):
    def test_persistent_database_file_is_private(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state" / "registry.sqlite3"
            store = RegistryStore(path)
            try:
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            finally:
                store.close()

    def test_persistent_database_uses_wal_and_busy_timeout(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "registry.sqlite3"
            store = RegistryStore(path)
            try:
                mode = store._db.execute("PRAGMA journal_mode").fetchone()[0]
                timeout = store._db.execute("PRAGMA busy_timeout").fetchone()[0]
                self.assertEqual(str(mode).lower(), "wal")
                self.assertGreaterEqual(timeout, 5000)
            finally:
                store.close()

    def test_schema_version_is_initialized(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "registry.sqlite3"
            store = RegistryStore(path)
            try:
                self.assertEqual(store._db.execute("PRAGMA user_version").fetchone()[0], 1)
            finally:
                store.close()

    def test_unversioned_existing_database_is_bootstrapped(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute("CREATE TABLE legacy_marker(value TEXT)")
            connection.commit()
            connection.close()

            store = RegistryStore(path)
            try:
                self.assertEqual(store._db.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertIsNotNone(
                    store._db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='integrations'"
                    ).fetchone()
                )
                self.assertIsNotNone(
                    store._db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='legacy_marker'"
                    ).fetchone()
                )
            finally:
                store.close()

    def test_unknown_future_schema_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "future.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute("PRAGMA user_version = 99")
            connection.commit()
            connection.close()
            with self.assertRaisesRegex(RuntimeError, "unsupported registry schema version"):
                RegistryStore(path)


    def test_discovery_snapshot_rolls_back_when_journal_id_conflicts(self):
        with tempfile.TemporaryDirectory() as temp:
            store = RegistryStore(Path(temp) / "registry.sqlite3")
            try:
                store.record_operation(
                    None, "seed", "test", OperationResult("success", "duplicate-discovery-id")
                )
                record = IntegrationRecord(
                    id="new.record", type="application", display_name="New",
                    adapter_id="adapter.mock", adapter_version="1.0.0",
                )
                with self.assertRaises(OperationIdConflictError):
                    store.commit_discovery(
                        "adapter.mock",
                        [record],
                        OperationResult("success", "duplicate-discovery-id"),
                    )
                self.assertIsNone(store.get("new.record"))
                self.assertEqual(len(store.list_operations()), 1)
            finally:
                store.close()

if __name__ == "__main__":
    unittest.main()
