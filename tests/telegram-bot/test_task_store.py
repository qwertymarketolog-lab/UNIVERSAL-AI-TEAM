import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TELEGRAM_BOT = ROOT / "integrations" / "telegram-bot"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TELEGRAM_BOT) not in sys.path:
    sys.path.insert(0, str(TELEGRAM_BOT))

from task_store import TaskStore


class TaskStoreTests(unittest.TestCase):
    def test_task_survives_store_reopen_and_response_is_retrievable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "tasks.sqlite3"
            store = TaskStore(path)
            task_id = store.create(123, 456, "/workspace/project", "inspect safely")
            store.update(task_id, status="DONE", session_id="ses_1", response="Report saved")

            reopened = TaskStore(path)
            task = reopened.get(task_id, 123)
            self.assertIsNotNone(task)
            self.assertEqual(task["status"], "DONE")
            self.assertEqual(task["session_id"], "ses_1")
            self.assertEqual(task["response"], "Report saved")

    def test_database_file_is_owner_only_on_posix(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private" / "tasks.sqlite3"
            TaskStore(path)
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_task_is_scoped_to_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = TaskStore(Path(tmp) / "tasks.sqlite3")
            task_id = store.create(123, 456, "/workspace/project", "private task")
            self.assertIsNone(store.get(task_id, 999))
            self.assertEqual(len(store.list_for_chat(123)), 1)
            self.assertEqual(store.list_for_chat(999), [])


if __name__ == "__main__":
    unittest.main()
