"""Tests for the UAT shared-memory identity foundation."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from integrations.memory_core import IdentityConflict, MemoryStore, MemoryStoreError


class MemoryStoreFoundationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "tasks.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute("""CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY, status TEXT NOT NULL
            )""")
            conn.execute("INSERT INTO tasks VALUES ('uat-legacy-01','QUEUED')")
        self.store = MemoryStore(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_migration_is_versioned_and_idempotent(self):
        self.assertEqual(self.store.schema_version(), 1)
        self.store._initialize()
        self.assertEqual(self.store.schema_version(), 1)

    def test_existing_task_rows_are_preserved(self):
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(
                conn.execute("SELECT task_id,status FROM tasks").fetchall(),
                [("uat-legacy-01", "QUEUED")],
            )

    def test_canonical_project_task_agent_run_ids_are_unique_and_linked(self):
        project = self.store.register_project("UAT", "https://example.invalid/repo")
        task = self.store.register_task(project)
        agent = self.store.register_agent("FREE", "primary")
        run = self.store.register_run(task, agent)
        self.assertTrue(project.startswith("prj_"))
        self.assertTrue(task.startswith("tsk_"))
        self.assertTrue(agent.startswith("agt_"))
        self.assertTrue(run.startswith("run_"))
        self.assertEqual(len({project, task, agent, run}), 4)

    def test_unknown_project_rejected(self):
        with self.assertRaises(KeyError):
            self.store.register_task("prj_missing")

    def test_legacy_mapping_is_idempotent_and_resolvable(self):
        project = self.store.register_project("UAT")
        self.assertEqual(
            self.store.map_legacy_id("task", "telegram-task-store", "uat-old", "tsk_new"),
            "tsk_new",
        )
        self.assertEqual(
            self.store.map_legacy_id("task", "telegram-task-store", "uat-old", "tsk_new"),
            "tsk_new",
        )
        self.assertEqual(
            self.store.resolve_legacy_id("task", "telegram-task-store", "uat-old"),
            "tsk_new",
        )

    def test_conflicting_legacy_mapping_is_rejected(self):
        self.store.map_legacy_id("task", "telegram", "old-1", "tsk_one")
        with self.assertRaises(IdentityConflict):
            self.store.map_legacy_id("task", "telegram", "old-1", "tsk_two")
        self.assertEqual(
            self.store.map_legacy_id("task", "sleepytoken", "old-2", "tsk_one"),
            "tsk_one",
        )

    def test_refuses_to_create_database_or_attach_non_task_database(self):
        missing = Path(self.temp.name) / "missing.sqlite3"
        with self.assertRaises(FileNotFoundError):
            MemoryStore(missing)
        other = Path(self.temp.name) / "other.sqlite3"
        with sqlite3.connect(other):
            pass
        with self.assertRaises(MemoryStoreError):
            MemoryStore(other)
        self.assertFalse(missing.exists())

    def test_legacy_ids_from_both_task_stores_can_share_one_canonical_task(self):
        self.store.map_legacy_id("task", "telegram-task-store", "uat-123", "tsk_shared")
        self.store.map_legacy_id("task", "sleepytoken-task-store", "st-456", "tsk_shared")
        self.assertEqual(
            self.store.resolve_legacy_id("task", "telegram-task-store", "uat-123"),
            "tsk_shared",
        )
        self.assertEqual(
            self.store.resolve_legacy_id("task", "sleepytoken-task-store", "st-456"),
            "tsk_shared",
        )

    def test_foreign_keys_reject_orphan_run(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.register_run("tsk_missing")


if __name__ == "__main__":
    unittest.main()
