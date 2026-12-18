import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "integrations" / "shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

from execution_contracts import (
    Approval,
    ApprovalScope,
    AuthorizationError,
    Evidence,
    ExecutionRequest,
    Principal,
    ProjectAccessDenied,
    ValidationError,
    canonical_json,
    require_path_contained,
)


class ExecutionContractTests(unittest.TestCase):
    def make_request(self, **overrides):
        values = {
            "request_id": "req-0001",
            "idempotency_key": "idem-0001",
            "task_id": "uat-0001",
            "chat_id": 123,
            "user_id": 456,
            "project_dir": "/workspace/project",
            "operation": "INSPECT",
            "mutates_workspace": False,
            "instruction": "Read the repository status safely",
            "timeout_seconds": 300,
        }
        values.update(overrides)
        return ExecutionRequest(**values)

    def test_request_hash_is_canonical_and_tamper_evident(self):
        first = self.make_request()
        second = self.make_request()

        self.assertEqual(first.request_hash, second.request_hash)
        self.assertRegex(first.request_hash, r"^[0-9a-f]{64}$")
        self.assertEqual(
            first.request_hash,
            first.compute_request_hash(),
        )
        self.assertEqual(
            first.to_dict()["request_hash"],
            first.request_hash,
        )
        changed = self.make_request(instruction="A different instruction")
        self.assertNotEqual(first.request_hash, changed.request_hash)

        tampered = first.to_dict()
        tampered["request_hash"] = "0" * 64
        with self.assertRaises(ValidationError):
            ExecutionRequest.from_dict(tampered)

    def test_request_round_trip_rejects_unknown_and_missing_fields(self):
        request = self.make_request()
        restored = ExecutionRequest.from_dict(request.to_dict())
        self.assertEqual(restored, request)

        extra = request.to_dict()
        extra["unexpected"] = True
        with self.assertRaises(ValidationError):
            ExecutionRequest.from_dict(extra)

        missing = request.to_dict()
        del missing["request_hash"]
        with self.assertRaises(ValidationError):
            ExecutionRequest.from_dict(missing)

    def test_project_path_must_be_absolute_normalized_and_non_root(self):
        for bad_path in ("relative/path", "/workspace/../secret", "/", "/a\\b", "/tmp/../x"):
            with self.subTest(path=bad_path):
                with self.assertRaises(ValidationError):
                    self.make_request(project_dir=bad_path)
        self.assertEqual(
            self.make_request(project_dir="/workspace/project-2").project_dir,
            "/workspace/project-2",
        )

    def test_mutation_contracts_are_detectable_and_approval_scope_disabled(self):
        self.assertTrue(self.make_request(mutates_workspace=True).is_mutation())
        self.assertTrue(self.make_request(operation="WRITE").is_mutation())
        self.assertFalse(self.make_request().is_mutation())

        request = self.make_request(mutates_workspace=True)
        with self.assertRaises(ValidationError):
            ApprovalScope.from_request(request)

    def test_approval_scope_strict_round_trip_and_expiry(self):
        request = self.make_request()
        scope = ApprovalScope.from_request(request)
        self.assertTrue(scope.matches_request(request))
        self.assertEqual(ApprovalScope.from_dict(scope.to_dict()), scope)

        approval = Approval(
            approval_id="apr-0001",
            request_hash=request.request_hash,
            scope=scope,
            granted_by=789,
            granted_at="2026-01-01T12:00:00+00:00",
            expires_at="2026-01-01T12:05:00+00:00",
        )
        self.assertEqual(Approval.from_dict(approval.to_dict()), approval)
        self.assertFalse(
            approval.is_expired(datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc))
        )
        self.assertTrue(
            approval.is_expired(datetime(2026, 1, 1, 12, 5, tzinfo=timezone.utc))
        )
        with self.assertRaises(ValidationError):
            Approval(
                approval_id="apr-0002",
                request_hash=request.request_hash,
                scope=scope,
                granted_by=789,
                granted_at="2026-01-01T12:05:00+00:00",
                expires_at="2026-01-01T12:00:00+00:00",
            )

    def test_evidence_is_strict_and_canonical_json_rejects_nan(self):
        evidence = Evidence(
            request_id="req-0001",
            request_hash="a" * 64,
            status="SUCCEEDED",
            summary="Read-only inspection complete",
            output="ok",
            metadata={"checked": True},
        )
        self.assertEqual(Evidence.from_dict(evidence.to_dict()), evidence)

        extra = evidence.to_dict()
        extra["extra"] = "nope"
        with self.assertRaises(ValidationError):
            Evidence.from_dict(extra)

        with self.assertRaises(ValidationError):
            Evidence(
                request_id="req-0001",
                request_hash="a" * 64,
                status="SUCCEEDED",
                summary="bad metadata",
                metadata={"value": float("nan")},
            )
        with self.assertRaises(ValueError):
            canonical_json({"value": float("nan")})

    def test_timestamps_require_timezone(self):
        with self.assertRaises(ValidationError):
            Approval(
                approval_id="apr-0003",
                request_hash="a" * 64,
                scope=ApprovalScope(
                    task_id="uat-0001",
                    chat_id=1,
                    user_id=2,
                    project_dir="/workspace/project",
                    operation="INSPECT",
                    mutates_workspace=False,
                ),
                granted_by=3,
                granted_at="2026-01-01T12:00:00",
                expires_at="2026-01-01T12:05:00",
            )

    def test_principal_round_trip_and_validation(self):
        principal = Principal(user_id=456, chat_id=123, roles=frozenset({"owner"}))
        self.assertEqual(Principal.from_dict(principal.to_dict()), principal)
        self.assertEqual(principal.to_dict()["roles"], ["owner"])
        self.assertIsInstance(AuthorizationError("denied"), Exception)
        with self.assertRaises(ValidationError):
            Principal(user_id=True)
        with self.assertRaises(ValidationError):
            Principal(user_id=1, chat_id=2, roles={"owner"})
        with self.assertRaises(ValidationError):
            Principal.from_dict({"user_id": 1, "chat_id": 2})

    def test_path_containment_blocks_traversal_and_symlink_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            outside = Path(tmp) / "outside"
            root.mkdir()
            outside.mkdir()
            inside_file = root / "inside.txt"
            inside_file.write_text("ok", encoding="utf-8")
            outside_file = outside / "secret.txt"
            outside_file.write_text("secret", encoding="utf-8")

            require_path_contained(str(root), str(inside_file))
            require_path_contained(str(root), str(root))

            with self.assertRaises(ProjectAccessDenied):
                require_path_contained(str(root), str(outside_file))
            with self.assertRaises(ProjectAccessDenied):
                require_path_contained(str(root), f"{root}/../outside/secret.txt")
            link = root / "escape"
            try:
                os.symlink(outside, link)
            except (OSError, NotImplementedError):
                link = None
            if link is not None:
                with self.assertRaises(ProjectAccessDenied):
                    require_path_contained(str(root), str(link / "secret.txt"))

    def test_path_containment_rejects_backslash_and_nul(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()

            with self.assertRaises(ProjectAccessDenied):
                require_path_contained(str(root), str(root) + "/sub\\evil")
            with self.assertRaises(ValidationError):
                require_path_contained(str(root), str(root) + "/a\x00b")

    def test_approval_expiry_boundary_is_inclusive(self):
        scope = ApprovalScope(
            task_id="uat-0001",
            chat_id=1,
            user_id=2,
            project_dir="/workspace/project",
            operation="INSPECT",
            mutates_workspace=False,
        )
        approval = Approval(
            approval_id="apr-boundary",
            request_hash="a" * 64,
            scope=scope,
            granted_by=3,
            granted_at="2026-01-01T11:59:00+00:00",
            expires_at="2026-01-01T12:00:00+00:00",
        )
        self.assertFalse(
            approval.is_expired(
                datetime(2026, 1, 1, 11, 59, 59, 999999, tzinfo=timezone.utc)
            )
        )
        self.assertTrue(
            approval.is_expired(datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc))
        )

    def test_execution_request_auto_computes_empty_hash(self):
        request = self.make_request(request_hash="")
        self.assertEqual(request.request_hash, request.compute_request_hash())
        self.assertRegex(request.request_hash, r"^[0-9a-f]{64}$")
        restored = ExecutionRequest.from_dict({**request.to_dict(), "request_hash": ""})
        self.assertEqual(restored.request_hash, request.compute_request_hash())


if __name__ == "__main__":
    unittest.main()
