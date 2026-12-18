"""Contract tests for the shared MemoryAPI facade."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from integrations.memory_core import MemoryAPI, MemoryStore


class MemoryAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "tasks.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "CREATE TABLE tasks (task_id TEXT PRIMARY KEY, status TEXT NOT NULL)"
            )
        self.store = MemoryStore(self.db)
        self.api = MemoryAPI(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def test_requires_initialized_memory_store(self):
        with self.assertRaises(TypeError):
            MemoryAPI(self.db)

    def test_identity_and_legacy_mapping_share_one_contract(self):
        project = self.api.register_project("UAT")
        task = self.api.register_task(project)
        agent = self.api.register_agent("FREE", "primary")
        run = self.api.register_run(task, agent)
        self.assertTrue(project.startswith("prj_"))
        self.assertTrue(task.startswith("tsk_"))
        self.assertTrue(agent.startswith("agt_"))
        self.assertTrue(run.startswith("run_"))
        self.assertEqual(
            self.api.map_legacy_id("task", "telegram", "old-1", task), task
        )
        self.assertEqual(self.api.resolve_legacy_id("task", "telegram", "old-1"), task)

    def test_event_and_knowledge_round_trip(self):
        project = self.api.register_project("UAT")
        task = self.api.register_task(project)
        event_id = self.api.append_event(
            "worker.completed", project_id=project, task_id=task,
            payload={"result": "ok"},
        )
        knowledge_id = self.api.record_knowledge(
            project, "decision", "Use shared API", "All teams call MemoryAPI.",
            task_id=task, confidence=0.9, metadata={"approved": True},
        )
        events = self.api.list_events(project, task_id=task)
        knowledge = self.api.search_knowledge(
            project, task_id=task, kind="decision", query="MemoryAPI"
        )
        self.assertEqual(events[0]["event_id"], event_id)
        self.assertEqual(events[0]["payload"], {"result": "ok"})
        self.assertEqual(knowledge[0]["knowledge_id"], knowledge_id)
        self.assertEqual(knowledge[0]["metadata"], {"approved": True})

    def test_project_scope_and_limits_are_preserved(self):
        project_a = self.api.register_project("A")
        project_b = self.api.register_project("B")
        self.api.record_knowledge(project_a, "fact", "A fact", "Only project A.")
        self.api.record_knowledge(project_b, "fact", "B fact", "Only project B.")
        self.assertEqual(len(self.api.search_knowledge(project_a)), 1)
        with self.assertRaises(ValueError):
            self.api.search_knowledge(project_a, limit=0)
        with self.assertRaises(ValueError):
            self.api.list_events(project_a, limit=501)

    def test_schema_version_is_exposed_read_only(self):
        self.assertEqual(self.api.schema_version, 2)


if __name__ == "__main__":
    unittest.main()
