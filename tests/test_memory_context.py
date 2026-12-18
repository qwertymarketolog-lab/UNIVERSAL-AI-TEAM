"""Tests for deterministic project-scoped bounded context assembly."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from integrations.memory_core import ContextEngine, MemoryAPI, MemoryStore


class ContextEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "tasks.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE tasks (task_id TEXT PRIMARY KEY, status TEXT NOT NULL)")
        self.api = MemoryAPI(MemoryStore(self.db))
        self.engine = ContextEngine(self.api)
        self.project = self.api.register_project("UAT")
        self.other_project = self.api.register_project("Other")
        self.task = self.api.register_task(self.project)

    def tearDown(self):
        self.temp.cleanup()

    def test_task_relevant_decision_precedes_project_fact(self):
        project_fact = self.api.record_knowledge(
            self.project, "fact", "General", "A general company fact."
        )
        task_decision = self.api.record_knowledge(
            self.project, "decision", "Worker design", "Use bounded shared memory.",
            task_id=self.task,
        )
        result = self.engine.build_context(
            self.project, task_id=self.task, query="bounded memory"
        )
        ids = [item["id"] for item in result["included"]]
        self.assertLess(ids.index(task_decision), ids.index(project_fact))
        self.assertIn("bounded shared memory", result["text"])

    def test_context_never_leaks_another_project(self):
        self.api.record_knowledge(
            self.other_project, "fact", "Private", "OTHER_PROJECT_SECRET"
        )
        result = self.engine.build_context(self.project)
        self.assertNotIn("OTHER_PROJECT_SECRET", result["text"])

    def test_token_budget_is_hard_bounded(self):
        self.api.record_knowledge(
            self.project, "knowledge", "Large", "x" * 5000
        )
        result = self.engine.build_context(self.project, max_tokens=120)
        self.assertLessEqual(len(result["text"]), 120 * 4)
        self.assertLessEqual(result["estimated_tokens"], 120)
        self.assertTrue(result["truncated"])

    def test_recent_events_are_selected_newest_first(self):
        first = self.api.append_event("first", project_id=self.project, payload={"n": 1})
        second = self.api.append_event("second", project_id=self.project, payload={"n": 2})
        result = self.engine.build_context(self.project)
        event_ids = [x["id"] for x in result["included"] if x["type"] == "recent_events"]
        self.assertEqual(event_ids[:2], [second, first])

    def test_invalid_limits_and_project_are_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.build_context("")
        with self.assertRaises(ValueError):
            self.engine.build_context(self.project, max_tokens=0)
        with self.assertRaises(ValueError):
            self.engine.build_context(self.project, event_limit=501)

    def test_task_knowledge_is_not_crowded_out_by_project_history(self):
        for index in range(5):
            self.api.record_knowledge(
                self.project, "fact", f"Project fact {index}", f"General fact {index}."
            )
        task_decision = self.api.record_knowledge(
            self.project, "decision", "Task-only decision", "Must remain retrievable.",
            task_id=self.task,
        )
        result = self.engine.build_context(
            self.project, task_id=self.task, knowledge_limit=2
        )
        included_ids = [item["id"] for item in result["included"]]
        self.assertIn(task_decision, included_ids)

    def test_section_headers_are_emitted_once(self):
        self.api.record_knowledge(self.project, "fact", "One", "First.")
        self.api.record_knowledge(self.project, "fact", "Two", "Second.")
        self.api.append_event("one", project_id=self.project)
        self.api.append_event("two", project_id=self.project)
        result = self.engine.build_context(self.project)
        self.assertEqual(result["text"].count("KNOWLEDGE"), 1)
        self.assertEqual(result["text"].count("RECENT EVENTS"), 1)

    def test_context_is_deterministic_for_same_snapshot(self):
        self.api.record_knowledge(self.project, "decision", "Stable", "Same result.")
        one = self.engine.build_context(self.project)
        two = self.engine.build_context(self.project)
        self.assertEqual(one["text"], two["text"])
        self.assertEqual(one["included"], two["included"])


if __name__ == "__main__":
    unittest.main()
