from __future__ import annotations
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'integrations' / 'host-adapter'))
from audit import audit_event
from project_registry import RegistryError, resolve_project
from project_security import AccessDenied, authorize_path, assert_session_project, opencode_permission_rules

def record(project_id, root, verified=True, paths=None, branches=None):
    return {"schema_version": 1, "project_id": project_id, "display_name": project_id.upper(),
        "github": {"repository_url": f"https://github.com/example/{project_id}.git", "allowed_branches": branches if branches is not None else ["main"]},
        "local": {"worktrees": [{"path": str(root), "state": "verified" if verified else "reported_unverified", "evidence": "fixture"}]},
        "access": {"allowed_paths": paths if paths is not None else ["src/**"],
                   "allowed_operations": ["read", "list", "glob", "grep"], "execution_enabled": False},
        "status": "active_verified" if verified else "registered_unverified",
        "verification": {"status": "verified" if verified else "unverified"}}

class RegistrySecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.registry = self.base / "registry"
        self.registry.mkdir()
        self.a, self.b = self.base / "project-a", self.base / "project-b"
        (self.a / "src").mkdir(parents=True)
        (self.b / "src").mkdir(parents=True)
        (self.a / "src/app.py").write_text("pass\n")
        (self.b / "src/secret.py").write_text("private\n")
        for root in (self.a, self.b):
            (root / ".git").mkdir()
            (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
            (root / ".git" / "config").write_text('[remote "origin"]\n    url = https://github.com/example/alpha.git\n')
    def tearDown(self):
        self.tmp.cleanup()
    def put(self, project_id="alpha", root=None, **kwargs):
        (self.registry / f"{project_id}.json").write_text(
            json.dumps(record(project_id, root or self.a, **kwargs)), encoding="utf-8")
    def project(self):
        return resolve_project("alpha", self.registry)
    def test_origin_mismatch_is_denied(self):
        self.put()
        (self.a / ".git" / "config").write_text('[remote "origin"]\n    url = https://github.com/example/beta.git\n')
        with self.assertRaises(RegistryError): self.project()
    def test_disallowed_checked_out_branch_is_denied(self):
        self.put(branches=["release"])
        with self.assertRaises(RegistryError): self.project()
    def test_unverified_project_is_denied(self):
        self.put(verified=False)
        with self.assertRaises(RegistryError): self.project()
    def test_empty_path_allowlist_denies_all(self):
        self.put(paths=[])
        with self.assertRaises(RegistryError): self.project()
    def test_unsafe_registry_path_pattern_is_rejected(self):
        self.put(paths=["../outside/**"])
        with self.assertRaises(RegistryError): self.project()
    def test_allowed_path_resolves_inside_project(self):
        self.put()
        self.assertEqual(authorize_path(self.project(), "src/app.py", "read"), (self.a / "src/app.py").resolve())
    def test_parent_traversal_is_denied(self):
        self.put()
        with self.assertRaises(AccessDenied): authorize_path(self.project(), "../project-b/src/secret.py", "read")
    def test_symlink_escape_is_denied(self):
        self.put()
        (self.a / "src/outside").symlink_to(self.b, target_is_directory=True)
        with self.assertRaises(AccessDenied): authorize_path(self.project(), "src/outside/secret.py", "read")
    def test_session_cannot_substitute_other_project_root(self):
        self.put()
        with self.assertRaises(AccessDenied): assert_session_project(self.project(), "alpha", str(self.b))
    def test_non_read_only_operation_is_denied(self):
        self.put()
        with self.assertRaises(AccessDenied): authorize_path(self.project(), "src/app.py", "write")
    def test_opencode_permissions_use_v1_map_and_default_deny(self):
        self.put(paths=["src/**"])
        rules = opencode_permission_rules(self.project())
        self.assertEqual(rules["*"], "deny")
        self.assertEqual(rules["read"]["src/**"], "allow")
        self.assertEqual(rules["read"]["*.env*"], "deny")
        self.assertEqual(rules["read"]["**/*.env*"], "deny")
        self.assertEqual(rules["external_directory"]["*"], "deny")
        self.assertNotIsInstance(rules, list)
    def test_two_projects_resolve_to_distinct_roots(self):
        self.put("alpha", self.a)
        (self.b / ".git" / "config").write_text(
            '[remote "origin"]\\n    url = https://github.com/example/beta.git\\n')
        (self.registry / "beta.json").write_text(
            json.dumps(record("beta", self.b)), encoding="utf-8")
        alpha = resolve_project("alpha", self.registry)
        beta = resolve_project("beta", self.registry)
        self.assertNotEqual(alpha.root, beta.root)
        self.assertEqual(alpha.root, self.a.resolve())
        self.assertEqual(beta.root, self.b.resolve())
        self.assertEqual(authorize_path(alpha, "src/app.py", "read").parent, self.a / "src")
        self.assertEqual(authorize_path(beta, "src/secret.py", "read").parent, self.b / "src")
        with self.assertRaises(AccessDenied):
            authorize_path(alpha, "../project-b/src/secret.py", "read")
        with self.assertRaises(AccessDenied):
            assert_session_project(alpha, "alpha", str(beta.root))
    def test_project_id_cannot_be_rebound_to_second_root(self):
        self.put("alpha", self.a)
        (self.registry / "alpha.json").write_text(
            json.dumps(record("alpha", self.b)), encoding="utf-8")
        (self.b / ".git" / "config").write_text(
            '[remote "origin"]\\n    url = https://github.com/example/alpha.git\\n')
        project = resolve_project("alpha", self.registry)
        self.assertEqual(project.root, self.b.resolve())
        with self.assertRaises(AccessDenied):
            assert_session_project(project, "alpha", str(self.a))
    def test_audit_log_contains_metadata_not_payload(self):
        target = self.base / "audit/events.jsonl"
        audit_event("adapter.request", project_id="alpha", operation="read", outcome="accepted",
                    request_id="req-1", audit_file=target)
        event = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(event["project_id"], "alpha")
        self.assertNotIn("payload", event)
        self.assertNotIn("secret", event)

if __name__ == "__main__":
    unittest.main()
