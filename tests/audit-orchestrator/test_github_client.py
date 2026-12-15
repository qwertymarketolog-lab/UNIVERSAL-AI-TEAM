import base64
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "audit-orchestrator"))

from github_client import GitHubAdapterError, GitHubAuditClient
from schema_validation import SchemaValidationError, validate_audit_report


SHA = "a" * 40


def report():
    return {
        "schema_version": "1.0", "run_id": "RUN-1", "auditor": "claude",
        "repository": "owner/repo", "commit_sha": SHA,
        "independent_first_pass": True, "findings": []
    }


class GitHubAdapterTests(unittest.TestCase):
    def test_read_uses_requested_branch(self):
        seen = {}
        def transport(method, url, headers, body):
            seen.update(method=method, url=url)
            return 200, {"name": "report.json"}
        client = GitHubAuditClient("owner", "repo", "audit/test", "token", transport)
        client.read_file("audit/reports/report.json")
        self.assertIn("ref=audit%2Ftest", seen["url"])

    def test_write_validates_and_encodes_report(self):
        seen = {}
        def transport(method, url, headers, body):
            seen.update(method=method, url=url, payload=json.loads(body))
            return 201, {"commit": {"sha": SHA}, "content": {"sha": SHA}}
        client = GitHubAuditClient("owner", "repo", "audit/test", "token", transport)
        result = client.write_json("audit/reports/claude.json", report(), message="add report")
        decoded = base64.b64decode(seen["payload"]["content"]).decode()
        self.assertEqual(report()["run_id"], json.loads(decoded)["run_id"])
        self.assertEqual(SHA, result["commit_sha"])

    def test_invalid_report_rejected_before_transport(self):
        called = []
        def transport(*args):
            called.append(True)
            return 201, {}
        client = GitHubAuditClient("owner", "repo", "audit/test", "token", transport)
        with self.assertRaises(SchemaValidationError):
            client.write_json("audit/reports/bad.json", {"schema_version": "1.0"}, message="bad")
        self.assertEqual([], called)

    def test_main_branch_write_rejected(self):
        with self.assertRaises(ValueError):
            GitHubAuditClient("owner", "repo", "main", "token", lambda *a: (200, {}))

    def test_non_audit_path_rejected(self):
        client = GitHubAuditClient("owner", "repo", "audit/test", "token", lambda *a: (200, {}))
        with self.assertRaises(ValueError):
            client.write_json("config/model-routing.json", report(), message="no")

    def test_report_overwrite_rejected(self):
        client = GitHubAuditClient("owner", "repo", "audit/test", "token", lambda *a: (200, {}))
        with self.assertRaises(ValueError):
            client.write_json("audit/reports/claude.json", report(), expected_sha=SHA, message="no")

    def test_task_create_is_allowed_without_sha(self):
        task = {
            "task_id": "T-1", "status": "PROPOSED", "repository": "owner/repo",
            "base_commit_sha": SHA, "branch": "feat/task", "approved_by_owner": False,
            "approved_finding_ids": [], "allowed_paths": [], "forbidden_paths": [],
            "allowed_models": [], "paid_inference": False,
            "automatic_paid_fallback": False, "acceptance_criteria": ["test"]
        }
        client = GitHubAuditClient("owner", "repo", "audit/test", "token", lambda *a: (201, {}))
        result = client.write_json("audit/tasks/task.json", task, message="new")
        self.assertEqual("audit/tasks/task.json", result["path"])
        self.assertIsNotNone(validate_audit_report(report()))

    def test_ready_task_requires_explicit_owner_approval(self):
        from schema_validation import validate_implementation_task
        task = {
            "task_id": "T-2", "status": "READY", "repository": "owner/repo",
            "base_commit_sha": SHA, "branch": "feat/task", "approved_by_owner": False,
            "approved_finding_ids": [], "allowed_paths": ["src/a.py"],
            "forbidden_paths": [], "allowed_models": ["opencode/free"],
            "paid_inference": False, "automatic_paid_fallback": False,
            "acceptance_criteria": ["tests pass"]
        }
        with self.assertRaises(SchemaValidationError):
            validate_implementation_task(task)
        task["approved_by_owner"] = True
        task["approval_reference"] = "owner-confirmation-001"
        self.assertEqual("T-2", validate_implementation_task(task)["task_id"])


if __name__ == "__main__":
    unittest.main()
