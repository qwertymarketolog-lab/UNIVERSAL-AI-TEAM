import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOT = ROOT / "integrations" / "telegram-bot"
WORKER = ROOT / "integrations" / "task-worker"
sys.path.insert(0, str(BOT))
sys.path.insert(0, str(WORKER))

from task_store import TaskStore
from worker import DEFAULT_MODEL, OpenCodeRunner, Worker, WorkerStore, authorize_project_for_worker, classify_agent_result, prepare_task_worktree, redact, validate_workspace


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "tasks.sqlite3"
        self.tasks = TaskStore(self.db)
        self.task_id = self.tasks.create(
            123, 456, str(self.root / "project"), "inspect project safely"
        )
        self.store = WorkerStore(self.db)

    def init_repo(self, path: Path, branch: str) -> None:
        path.mkdir()
        subprocess.run(["git", "init", "-b", branch, str(path)], check=True,
                       capture_output=True, timeout=10)
        subprocess.run(
            ["git", "-C", str(path), "-c", "user.name=UAT Tests",
             "-c", "user.email=uat-tests@example.invalid",
             "commit", "--allow-empty", "-m", "test baseline"],
            check=True, capture_output=True, timeout=10,
        )

    def test_worker_heartbeat_is_visible_through_shared_task_store(self):
        self.store.heartbeat("worker-a", "IDLE")
        rows = self.tasks.list_worker_heartbeats()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["worker_id"], "worker-a")
        self.assertEqual(rows[0]["status"], "IDLE")
        self.assertNotIn("token", rows[0])

    def test_claim_is_exclusive_between_workers(self):
        first = self.store.claim("worker-a", 90, 2)
        second = self.store.claim("worker-b", 90, 2)
        self.assertEqual(first["task_id"], self.task_id)
        self.assertIsNone(second)
        self.assertEqual(self.store.task_status(self.task_id), "RUNNING")

    def test_expired_lease_can_be_reclaimed(self):
        first = self.store.claim("worker-a", 90, 3)
        self.assertIsNotNone(first)
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE worker_leases SET lease_expires_at='2000-01-01T00:00:00+00:00' WHERE task_id=?",
                (self.task_id,),
            )
        second = self.store.claim("worker-b", 90, 3)
        self.assertEqual(second["task_id"], self.task_id)
        with sqlite3.connect(self.db) as conn:
            attempts = conn.execute(
                "SELECT attempts FROM worker_leases WHERE task_id=?", (self.task_id,)
            ).fetchone()[0]
        self.assertEqual(attempts, 2)

    def test_retry_budget_exhaustion_moves_task_to_hold(self):
        self.store.claim("worker-a", 90, 1)
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE worker_leases SET lease_expires_at='2000-01-01T00:00:00+00:00' WHERE task_id=?",
                (self.task_id,),
            )
        self.assertIsNone(self.store.claim("worker-b", 90, 1))
        self.assertEqual(self.store.task_status(self.task_id), "HOLD")

    def test_paid_or_non_opencode_model_is_rejected(self):
        with self.assertRaises(ValueError):
            OpenCodeRunner("beget/paid-model", "uat-autonomous-lead", 60)
        with self.assertRaises(ValueError):
            OpenCodeRunner("opencode/example-paid", "uat-autonomous-lead", 60)
        self.assertEqual(
            OpenCodeRunner("opencode/deepseek-v4.1-flash-free", "uat-autonomous-lead", 60).model,
            "opencode/deepseek-v4.1-flash-free",
        )
        with self.assertRaises(ValueError):
            OpenCodeRunner(DEFAULT_MODEL, "lead", 60)

    def test_agent_result_requires_explicit_status(self):
        self.assertEqual(classify_agent_result("STATUS: DONE\nresult")[0], "DONE")
        self.assertEqual(classify_agent_result("STATUS: BLOCKED_QUOTA\nquota")[0], "HOLD")
        self.assertEqual(classify_agent_result("STATUS: FAILED\nfailure")[0], "FAILED")
        self.assertEqual(classify_agent_result("no status marker")[0], "HOLD")
        self.assertEqual(classify_agent_result("STATUS: MAYBE\nunknown")[0], "HOLD")

    def test_secret_patterns_are_redacted(self):
        raw = "api_key=abc123 secret:xyz Bearer abc.def.ghi ghp_12345678901234567890"
        safe = redact(raw)
        self.assertNotIn("abc123", safe)
        self.assertNotIn("xyz", safe)
        self.assertNotIn("abc.def.ghi", safe)
        self.assertNotIn("ghp_12345678901234567890", safe)
        self.assertIn("[REDACTED]", safe)

    def test_workspace_must_be_inside_allowed_root_and_non_main_branch(self):
        project = self.root / "project"
        self.init_repo(project, "worker/test")
        self.assertEqual(validate_workspace(str(project), (self.root,)), project.resolve())
        with self.assertRaises(ValueError):
            validate_workspace(str(project), (self.root / "other",))


    def test_task_worktree_is_created_on_dedicated_branch_and_resumed(self):
        project = self.root / "source"
        self.init_repo(project, "main")
        worktrees = self.root / "worktrees"
        worktrees.mkdir()
        first = prepare_task_worktree(str(project), self.task_id, (self.root,), worktrees)
        second = prepare_task_worktree(str(project), self.task_id, (self.root,), worktrees)
        self.assertEqual(first, second)
        branch = subprocess.run(
            ["git", "-C", str(first), "branch", "--show-current"],
            check=True, capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        self.assertEqual(branch, "uat-task/" + self.task_id)

    def test_dirty_source_repository_is_not_used_for_new_task_worktree(self):
        project = self.root / "dirty-source"
        project.mkdir()
        subprocess.run(["git", "init", "-b", "main", str(project)], check=True,
                       capture_output=True, timeout=10)
        (project / "owner-change.txt").write_text("preserve", encoding="utf-8")
        worktrees = self.root / "worktrees"
        worktrees.mkdir()
        with self.assertRaises(ValueError):
            prepare_task_worktree(str(project), self.task_id, (self.root,), worktrees)
        self.assertEqual((project / "owner-change.txt").read_text(encoding="utf-8"), "preserve")


    def test_autonomous_profile_is_free_and_has_no_prompt_for_allowed_work(self):
        profile_path = ROOT / "integrations" / "opencode" / "autonomous-worker-agent.jsonc.example"
        source = "\n".join(
            line for line in profile_path.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("//")
        )
        profile = json.loads(source)["agent"]
        lead = profile["uat-autonomous-lead"]
        self.assertTrue(lead["model"].startswith("opencode/"))
        self.assertTrue(lead["model"].endswith("-free"))
        self.assertEqual(lead["permission"]["edit"], "allow")
        self.assertEqual(lead["permission"]["write"], "allow")
        self.assertEqual(lead["permission"]["question"], "deny")
        self.assertEqual(lead["permission"]["bash"]["*"], "deny")
        self.assertEqual(lead["permission"]["task"]["uat-autonomous-coder"], "allow")
        for role in ("uat-autonomous-architect", "uat-autonomous-build",
                     "uat-autonomous-qa", "uat-autonomous-auditor"):
            self.assertTrue(profile[role]["model"].endswith("-free"))
            self.assertEqual(profile[role]["permission"]["edit"], "deny")
            self.assertEqual(profile[role]["permission"]["write"], "deny")


    def test_unverified_project_registry_denies_worker_execution(self):
        project = self.root / "project"
        self.init_repo(project, "work/test")
        worktrees = self.root / "worktrees"
        worktrees.mkdir()
        registry = self.root / "registry"
        registry.mkdir()
        record = {
            "project_id": "test-project",
            "status": "registered_unverified",
            "verification": {"status": "unverified"},
            "local": {"worktrees": [{"path": str(project), "state": "reported_unverified"}]},
        }
        (registry / "test-project.json").write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(ValueError):
            authorize_project_for_worker(str(project), registry, worktrees, DEFAULT_MODEL)

    def test_worker_completes_task_using_injected_runner(self):
        project = self.root / "project"
        self.init_repo(project, "worker/test")

        class FakeRunner:
            model = DEFAULT_MODEL

            def run(self, task, workspace, heartbeat, cancelled):
                heartbeat()
                self.assert_workspace = workspace
                return "STATUS: DONE\nverified test result"

        worktree_root = self.root / "worktrees"
        worktree_root.mkdir()
        registry_root = self.root / "registry"
        registry_root.mkdir()
        registry_record = {
            "project_id": "test-project",
            "status": "active_verified",
            "verification": {"status": "verified"},
            "access": {"execution_enabled": False},
            "local": {"worktrees": [{"path": str(project), "state": "verified"}]},
            "worker_access": {
                "enabled": True,
                "worktree_root": str(worktree_root),
                "allowed_branches": ["worker/test"],
                "allowed_paths": ["**"],
                "allowed_models": [DEFAULT_MODEL],
                "allow_network": False,
                "allow_install": False,
                "allow_system": False,
                "allow_git_publish": False,
                "allow_commit": False,
                "allow_paid_fallback": False,
                "allow_secret_access": False,
                "allow_shell_unlisted": False,
                "allow_external_directories": False,
            },
        }
        (registry_root / "test-project.json").write_text(
            json.dumps(registry_record), encoding="utf-8"
        )
        worker = Worker(
            self.store, FakeRunner(), (self.root,), worktree_root, registry_root,
            "worker-test", poll_seconds=1, lease_seconds=60, max_attempts=1,
        )
        worker.run(once=True)
        result = self.tasks.get(self.task_id, 123)
        self.assertEqual(result["status"], "DONE")
        self.assertIn("verified test result", result["response"])
        self.assertIn("uat-task/" + self.task_id, result["response"])
        self.assertTrue((worktree_root / self.task_id / ".git").exists())


if __name__ == "__main__":
    unittest.main()
