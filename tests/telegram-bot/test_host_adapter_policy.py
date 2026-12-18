import copy
import json
import os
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

from host_adapter_policy import HostAdapterPolicy, build_policy_from_env
from integrations.shared.execution_contracts import (
    EC_PROJECT_ACCESS_DENIED,
    ExecutionRequest,
    ProjectAccessDenied,
)


def make_record(project_id, worktree_path):
    return {
        "schema_version": 1,
        "project_id": project_id,
        "display_name": project_id.upper(),
        "github": {
            "repository_url": f"https://github.com/example/{project_id}.git",
            "allowed_branches": ["main"],
        },
        "local": {
            "worktrees": [
                {
                    "path": str(worktree_path),
                    "state": "verified",
                    "evidence": "unit-test fixture",
                }
            ]
        },
        "access": {
            "allowed_paths": ["src/**"],
            "allowed_operations": ["read", "list", "glob", "grep"],
            "execution_enabled": False,
        },
        "status": "active_verified",
        "verification": {
            "status": "verified",
            "checked_at": "2026-12-17T00:00:00Z",
            "notes": "unit-test fixture",
        },
    }


def make_request(project_dir, operation="INSPECT", mutates_workspace=False):
    return ExecutionRequest(
        request_id="req-1",
        idempotency_key="idem-1",
        task_id="task-1",
        chat_id=100,
        user_id=200,
        project_dir=str(project_dir),
        operation=operation,
        mutates_workspace=mutates_workspace,
        instruction="Perform read-only inspection",
        timeout_seconds=300,
    )


class HostAdapterPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.registry = self.root / "registry"
        self.registry.mkdir()
        self.project = self.root / "alpha"
        self.project.mkdir()
        self.record = make_record("alpha", self.project)
        self.write_record(self.record)

    def write_record(self, record, filename=None):
        name = filename if filename is not None else f"{record['project_id']}.json"
        path = self.registry / name
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def policy(self, **kwargs):
        return HostAdapterPolicy(registry_path=self.registry, **kwargs)

    def assert_denied(self, callable_obj, *args, **kwargs):
        with self.assertRaises(ProjectAccessDenied) as ctx:
            callable_obj(*args, **kwargs)
        self.assertIn(EC_PROJECT_ACCESS_DENIED, str(ctx.exception))

    def test_verified_project_authorizes_and_resolves_id(self):
        policy = self.policy()
        request = make_request(self.project)
        policy.authorize(request)
        self.assertEqual(policy.resolve_project_id(str(self.project)), "alpha")

    def test_unverified_statuses_are_denied(self):
        cases = [
            ("registered_unverified", "verified"),
            ("active_verified", "unverified"),
            ("disabled", "verified"),
            ("hold", "verified"),
        ]
        policy = self.policy()
        for status, verification_status in cases:
            with self.subTest(status=status, verification=verification_status):
                record = copy.deepcopy(self.record)
                record["status"] = status
                record["verification"]["status"] = verification_status
                self.write_record(record)
                self.assert_denied(policy.authorize, make_request(self.project))
                self.assert_denied(
                    policy.resolve_project_id, str(self.project)
                )

    def test_empty_allowed_paths_denied(self):
        record = copy.deepcopy(self.record)
        record["access"]["allowed_paths"] = []
        self.write_record(record)
        self.assert_denied(self.policy().authorize, make_request(self.project))

    def test_execution_enabled_missing_or_true_denied(self):
        policy = self.policy()
        missing = copy.deepcopy(self.record)
        del missing["access"]["execution_enabled"]
        self.write_record(missing)
        self.assert_denied(policy.authorize, make_request(self.project))

        enabled = copy.deepcopy(self.record)
        enabled["access"]["execution_enabled"] = True
        self.write_record(enabled)
        self.assert_denied(policy.authorize, make_request(self.project))

        # Constructor flag is compatibility-only and cannot bypass schema.
        self.assert_denied(
            self.policy(execution_enabled=True).authorize,
            make_request(self.project),
        )

    def test_request_for_unregistered_or_outside_path_denied(self):
        outside = self.root / "outside"
        outside.mkdir()
        self.assert_denied(
            self.policy().authorize, make_request(outside)
        )
        self.assert_denied(
            self.policy().resolve_project_id, str(outside)
        )

    def test_two_records_claiming_same_verified_root_denied(self):
        second = make_record("beta", self.project)
        self.write_record(second)
        policy = self.policy()
        self.assert_denied(policy.authorize, make_request(self.project))
        self.assert_denied(policy.resolve_project_id, str(self.project))

    def test_symlink_outside_and_missing_path_denied(self):
        outside = self.root / "outside"
        outside.mkdir()
        link = self.root / "linked-outside"
        os.symlink(outside, link)
        policy = self.policy()
        self.assert_denied(policy.authorize, make_request(link))
        self.assert_denied(
            policy.authorize, make_request(self.root / "does-not-exist")
        )

    def test_mutation_request_denied(self):
        policy = self.policy()
        self.assert_denied(
            policy.authorize,
            make_request(self.project, operation="WRITE"),
        )
        self.assert_denied(
            policy.authorize,
            make_request(self.project, mutates_workspace=True),
        )

    def test_operator_allowed_paths_use_real_containment(self):
        sibling = self.root / "alpha-extra"
        sibling.mkdir()
        self.write_record(make_record("beta", sibling))
        policy = self.policy(allowed_paths=(str(self.project),))
        policy.authorize(make_request(self.project))
        # String-prefix containment would wrongly accept alpha-extra.
        self.assert_denied(policy.authorize, make_request(sibling))

        # Nested child path inside the allowed root is contained.
        child = self.root / "container" / "child"
        child.mkdir(parents=True)
        self.write_record(make_record("gamma", child))
        container_policy = self.policy(allowed_paths=(str(self.root / "container"),))
        container_policy.authorize(make_request(child))

    def test_invalid_registry_json_and_filename_stem_mismatch_denied(self):
        (self.registry / "broken.json").write_text("{not json", encoding="utf-8")
        policy = self.policy()
        self.assert_denied(policy.authorize, make_request(self.project))
        self.assert_denied(
            policy.resolve_project_id, str(self.project)
        )

        (self.registry / "broken.json").unlink()
        self.write_record(self.record, filename="other.json")
        self.assert_denied(policy.authorize, make_request(self.project))

    def test_symlink_registry_entry_denied(self):
        target = self.write_record(self.record, filename="alpha.json")
        # Replace with a symlink to a copy outside the registry.
        copy_path = self.root / "alpha-copy.json"
        copy_path.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        target.unlink()
        os.symlink(copy_path, target)
        self.assert_denied(
            self.policy().authorize, make_request(self.project)
        )

    def test_regular_non_json_registry_file_is_ignored(self):
        (self.registry / "README.md").write_text(
            "# Projects registry\n", encoding="utf-8"
        )
        policy = self.policy()
        policy.authorize(make_request(self.project))
        self.assertEqual(policy.resolve_project_id(str(self.project)), "alpha")

    def test_symlink_non_json_registry_entry_denied(self):
        outside = self.root / "outside.md"
        outside.write_text("# Outside\n", encoding="utf-8")
        os.symlink(outside, self.registry / "README.md")
        policy = self.policy()
        self.assert_denied(policy.authorize, make_request(self.project))
        self.assert_denied(
            policy.resolve_project_id, str(self.project)
        )

    def test_directory_registry_entry_denied(self):
        (self.registry / "nested").mkdir()
        policy = self.policy()
        self.assert_denied(policy.authorize, make_request(self.project))
        self.assert_denied(
            policy.resolve_project_id, str(self.project)
        )

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFO support")
    def test_special_file_registry_entry_denied(self):
        fifo = self.registry / "special.json"
        os.mkfifo(fifo)

        def cleanup_fifo():
            try:
                fifo.unlink()
            except FileNotFoundError:
                pass

        self.addCleanup(cleanup_fifo)
        policy = self.policy()
        self.assert_denied(policy.authorize, make_request(self.project))
        self.assert_denied(
            policy.resolve_project_id, str(self.project)
        )
        self.assert_denied(policy.list_projects)
        self.assert_denied(policy.find_project_dir, "alpha")

    def test_resolve_project_id_is_unambiguous(self):
        policy = self.policy()
        self.assertEqual(policy.resolve_project_id(str(self.project)), "alpha")
        with self.assertRaises(ProjectAccessDenied):
            policy.resolve_project_id(str(self.root / "unregistered"))

    def test_build_policy_from_env_does_not_enable_mutation(self):
        policy = build_policy_from_env({
            "UAT_REGISTRY_PATH": str(self.registry),
            "UAT_ALLOWED_PATHS": str(self.project),
            "UAT_STRICT_CONTAINMENT": "true",
            "UAT_EXECUTION_ENABLED": "true",
        })
        policy.authorize(make_request(self.project))
        self.assert_denied(
            policy.authorize,
            make_request(self.project, operation="WRITE"),
        )

    def test_list_projects_returns_sorted_safe_metadata(self):
        beta = make_record("beta", self.root / "beta-worktree")
        beta["display_name"] = ""
        beta["local"]["worktrees"] = []
        self.write_record(beta)
        # Insertion order must not determine output order.
        projects = self.policy(execution_enabled=True).list_projects()
        self.assertEqual([item["project_id"] for item in projects], ["alpha", "beta"])

        alpha = projects[0]
        self.assertEqual(
            set(alpha),
            {
                "project_id",
                "display_name",
                "status",
                "verification_status",
                "execution_enabled",
                "allowed_operations",
                "worktree_available",
            },
        )
        self.assertEqual(alpha["display_name"], "ALPHA")
        self.assertEqual(alpha["status"], "active_verified")
        self.assertEqual(alpha["verification_status"], "verified")
        self.assertIs(alpha["execution_enabled"], False)
        self.assertEqual(
            alpha["allowed_operations"], ["read", "list", "glob", "grep"]
        )
        self.assertIs(alpha["worktree_available"], True)

        self.assertEqual(projects[1]["display_name"], "beta")
        self.assertIs(projects[1]["worktree_available"], False)

        rendered = json.dumps(projects)
        self.assertNotIn(str(self.project), rendered)
        self.assertNotIn("worktree_path", rendered)
        self.assertNotIn("path", alpha)

    def test_find_project_dir_returns_single_valid_recorded_path(self):
        policy = self.policy()
        self.assertEqual(policy.find_project_dir("alpha"), str(self.project))
        self.assertIsNone(policy.find_project_dir("unknown"))
        self.assertIsNone(policy.find_project_dir(""))
        self.assertIsNone(policy.find_project_dir(None))

    def test_find_project_dir_rejects_ambiguous_and_unsafe_paths(self):
        cases = {
            "multiple": [
                {"path": str(self.project), "state": "verified"},
                {"path": str(self.root / "other"), "state": "verified"},
            ],
            "relative": [{"path": "relative/path", "state": "verified"}],
            "traversal": [{"path": "/root/../etc", "state": "verified"}],
            "backslash": [{"path": "/root\\other", "state": "verified"}],
            "nul": [{"path": "/root/bad\x00path", "state": "verified"}],
            "root": [{"path": "/", "state": "verified"}],
            "double_slash": [{"path": "//root/path", "state": "verified"}],
            "non_string": [{"path": 123, "state": "verified"}],
            "empty": [],
        }
        policy = self.policy()
        for name, worktrees in cases.items():
            with self.subTest(case=name):
                record = copy.deepcopy(self.record)
                record["local"]["worktrees"] = worktrees
                self.write_record(record)
                self.assertIsNone(policy.find_project_dir("alpha"))

    def test_introspection_does_not_bypass_authorize(self):
        unverified = copy.deepcopy(self.record)
        unverified["status"] = "registered_unverified"
        unverified["verification"]["status"] = "unverified"
        self.write_record(unverified)
        policy = self.policy()

        # Introspection reports metadata and the recorded path syntactically.
        projects = policy.list_projects()
        self.assertEqual(projects[0]["status"], "registered_unverified")
        self.assertEqual(projects[0]["verification_status"], "unverified")
        self.assertIs(projects[0]["worktree_available"], True)
        self.assertEqual(policy.find_project_dir("alpha"), str(self.project))

        # Authorization remains fail-closed for the same project.
        self.assert_denied(policy.authorize, make_request(self.project))
        self.assert_denied(policy.resolve_project_id, str(self.project))

    def test_introspection_fails_closed_on_invalid_registry(self):
        (self.registry / "broken.json").write_text("{not json", encoding="utf-8")
        policy = self.policy()
        self.assert_denied(policy.list_projects)
        self.assert_denied(policy.find_project_dir, "alpha")


if __name__ == "__main__":
    unittest.main()
