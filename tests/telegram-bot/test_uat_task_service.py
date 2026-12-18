import json
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TELEGRAM_BOT = ROOT / "integrations" / "telegram-bot"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TELEGRAM_BOT) not in sys.path:
    sys.path.insert(0, str(TELEGRAM_BOT))

from task_store import TaskStore, TaskStoreConflict
from uat_task_service import UATTaskService

from integrations.shared.execution_contracts import (
    ApprovalError,
    AuthorizationError,
    EC_APPROVAL_EXPIRED,
    EC_APPROVAL_MISMATCH,
    EC_APPROVAL_MISSING,
    EC_APPROVAL_USED,
    EC_EXECUTOR_FAILURE,
    EC_INVALID_EVIDENCE,
    EC_NO_EXECUTION_BACKEND,
    EC_NO_TRUSTED_IDENTITY_PROVIDER,
    EC_PROJECT_ACCESS_DENIED,
    EC_RECOVERY_REQUIRED,
    EC_STATE_TERMINAL,
    EC_UNAUTHORIZED_APPROVER,
    Evidence,
    ExecutionDenied,
    ExecutionRequest,
    IdempotencyConflict,
    Principal,
    ProjectAccessDenied,
    ValidationError,
    canonical_json,
)


class MutableClock:
    def __init__(self):
        self.current = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.current

    def advance(self, seconds):
        self.current = self.current + timedelta(seconds=seconds)


class AllowTestProjectPolicy:
    """TEST-ONLY policy double; production wiring must use Project Registry."""

    def __init__(self, allowed_project="/workspace/project"):
        self.allowed_project = allowed_project

    def authorize(self, request):
        if request.project_dir != self.allowed_project:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)


class RegistryPolicyFixture:
    """TEST-ONLY double mirroring fail-closed registry checks; not production auth."""

    def __init__(self, *, registered=True, execution_enabled=False, allowed_paths=()):
        self.registered = registered
        self.execution_enabled = execution_enabled
        self.allowed_paths = tuple(allowed_paths)

    def authorize(self, request):
        if not self.registered:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
        if not self.execution_enabled:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
        if not self.allowed_paths:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
        if request.project_dir not in self.allowed_paths:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)


class BrokenTestProjectPolicy:
    """TEST-ONLY policy double that raises unexpectedly."""

    def authorize(self, request):
        raise RuntimeError("policy internal detail secret-value")


class UATTaskServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = TaskStore(Path(self.tmp.name) / "tasks.db")
        self.clock = MutableClock()
        self.principal = Principal(
            user_id=456, chat_id=123, roles=frozenset({"owner"})
        )
        self.executor_calls = []
        self.executor_behavior = "success"
        self.service = UATTaskService(
            self.store,
            executor=self._executor,
            clock=self.clock,
            principal_provider=lambda: self.principal,
            project_policy=AllowTestProjectPolicy(),
        )

    def _executor(self, request):
        self.executor_calls.append(request.request_id)
        if self.executor_behavior == "success":
            return Evidence(
                request_id=request.request_id,
                request_hash=request.request_hash,
                status="SUCCEEDED",
                summary="Read-only inspection complete",
                output="ok",
            )
        if self.executor_behavior == "raise":
            raise RuntimeError("executor exploded with secret-value")
        if self.executor_behavior == "invalid_object":
            return object()
        if self.executor_behavior == "wrong_request":
            return Evidence(
                request_id="req-other",
                request_hash="b" * 64,
                status="SUCCEEDED",
                summary="wrong request",
            )
        raise AssertionError("unknown executor behavior")

    def make_task(self, project_dir="/workspace/project", prompt="inspect safely"):
        task_id = self.service.create_task(project_dir, prompt)
        self.assertIsNotNone(self.store.get_task_contract(task_id, 123))
        return task_id

    def make_request(
        self,
        task_id,
        *,
        operation="INSPECT",
        instruction="Read repository status safely",
        idempotency_key="idem-0001",
        request_id="req-0001",
    ):
        return self.service.build_request(
            task_id,
            operation=operation,
            instruction=instruction,
            idempotency_key=idempotency_key,
            request_id=request_id,
        )

    def prepare(
        self,
        *,
        task_id=None,
        request_id="req-0001",
        idempotency_key="idem-0001",
        approval_id="apr-0001",
    ):
        if task_id is None:
            task_id = self.make_task()
        request = self.make_request(
            task_id, request_id=request_id, idempotency_key=idempotency_key
        )
        approval = self.service.approve_request(
            request, ttl_seconds=300, approval_id=approval_id
        )
        return task_id, request, approval

    def test_create_task_persists_contract_and_created_task(self):
        task_id = self.service.create_task("/workspace/project", "inspect safely")
        task = self.service.get_task(task_id, 123)
        self.assertEqual(task["status"], "QUEUED")
        self.assertEqual(task["user_id"], 456)
        self.assertEqual(task["chat_id"], 123)
        self.assertEqual(task["project_dir"], "/workspace/project")
        contract = json.loads(self.store.get_task_contract(task_id, 123))
        self.assertEqual(contract["task_id"], task_id)
        self.assertEqual(contract["status"], "QUEUED")

    def test_invalid_task_input_rejected_before_store_write(self):
        with self.assertRaises(ValidationError):
            self.service.create_task("/tmp/../x", "inspect safely")
        self.assertEqual(self.store.list_for_chat(123), [])

    def test_successful_execution_consumes_approval_and_sets_evidence(self):
        task_id, request, approval = self.prepare()
        result = self.service.execute_request(request, approval.approval_id)
        self.assertEqual(result.status, "SUCCEEDED")
        self.assertFalse(result.replayed)
        self.assertEqual(result.output, "ok")
        self.assertEqual(self.executor_calls, [request.request_id])

        approval_row = self.service.get_approval(approval.approval_id)
        self.assertEqual(approval_row["status"], "CONSUMED")
        self.assertIsNotNone(approval_row["consumed_at"])
        task = self.service.get_task(task_id, 123)
        self.assertEqual(task["status"], "DONE")
        self.assertEqual(task["response"], "ok")
        execution = self.service.get_execution(request.request_id, 123)
        self.assertEqual(execution["status"], "SUCCEEDED")
        self.assertIsNotNone(execution["evidence_json"])
        evidence_rows = self.service.list_evidence(task_id, 123)
        self.assertEqual(len(evidence_rows), 1)
        self.assertEqual(evidence_rows[0]["request_id"], request.request_id)
        self.assertEqual(evidence_rows[0]["status"], "SUCCEEDED")

    def test_replay_returns_cached_evidence_without_reexecuting(self):
        task_id, request, approval = self.prepare()
        first = self.service.execute_request(request, approval.approval_id)
        second = self.service.execute_request(request, approval.approval_id)
        self.assertEqual(first.status, "SUCCEEDED")
        self.assertEqual(second.status, "SUCCEEDED")
        self.assertTrue(second.replayed)
        self.assertEqual(second.output, first.output)
        self.assertEqual(self.executor_calls, [request.request_id])
        self.assertEqual(len(self.service.list_evidence(task_id, 123)), 1)

    def test_expired_approval_is_denied_before_claim(self):
        task_id, request, approval = self.prepare()
        self.clock.advance(301)
        with self.assertRaises(ApprovalError) as caught:
            self.service.execute_request(request, approval.approval_id)
        self.assertEqual(str(caught.exception), EC_APPROVAL_EXPIRED)
        self.assertEqual(self.executor_calls, [])
        execution = self.service.get_execution(request.request_id, 123)
        self.assertEqual(execution["status"], "CREATED")
        approval_row = self.service.get_approval(approval.approval_id)
        self.assertEqual(approval_row["status"], "ACTIVE")
        self.assertEqual(self.service.get_task(task_id, 123)["status"], "APPROVED")

    def test_approval_cannot_be_reused_for_different_request(self):
        task_id = self.make_task()
        first = self.make_request(
            task_id, request_id="req-0001", idempotency_key="idem-0001"
        )
        approval = self.service.approve_request(
            first, ttl_seconds=300, approval_id="apr-0001"
        )
        second = self.make_request(
            task_id,
            instruction="Different read-only instruction",
            request_id="req-0002",
            idempotency_key="idem-0002",
        )
        with self.assertRaises(ApprovalError) as caught:
            self.service.execute_request(second, approval.approval_id)
        self.assertEqual(str(caught.exception), EC_APPROVAL_MISMATCH)
        self.assertEqual(self.executor_calls, [])
        self.assertEqual(
            self.service.get_execution(second.request_id, 123)["status"], "CREATED"
        )
        self.assertEqual(
            self.service.get_approval(approval.approval_id)["status"], "ACTIVE"
        )

    def test_mutation_requests_are_rejected(self):
        task_id = self.make_task()
        with self.assertRaises(ExecutionDenied):
            self.service.build_request(
                task_id, operation="WRITE", instruction="mutate repository"
            )
        with self.assertRaises(ExecutionDenied):
            self.service.build_request(
                task_id,
                operation="INSPECT",
                instruction="mutate repository",
                mutates_workspace=True,
            )
        _, _, approval = self.prepare(task_id=task_id)
        forged = ExecutionRequest(
            request_id="req-forged",
            idempotency_key="idem-forged",
            task_id=task_id,
            chat_id=123,
            user_id=456,
            project_dir="/workspace/project",
            operation="WRITE",
            mutates_workspace=True,
            instruction="mutate repository",
        )
        with self.assertRaises(ExecutionDenied):
            self.service.execute_request(forged, approval.approval_id)
        self.assertEqual(self.executor_calls, [])

    def test_changed_request_reusing_identity_conflicts(self):
        task_id = self.make_task()
        self.make_request(
            task_id, request_id="req-0001", idempotency_key="idem-0001"
        )
        with self.assertRaises(IdempotencyConflict):
            self.make_request(
                task_id,
                instruction="Changed instruction",
                request_id="req-0001",
                idempotency_key="idem-0001",
            )
        forged = ExecutionRequest(
            request_id="req-0001",
            idempotency_key="idem-0001",
            task_id=task_id,
            chat_id=123,
            user_id=456,
            project_dir="/workspace/project",
            operation="INSPECT",
            mutates_workspace=False,
            instruction="Changed instruction",
        )
        with self.assertRaises(IdempotencyConflict):
            self.service.execute_request(forged, "apr-any")

    def test_missing_approval_denied_without_starting_execution(self):
        _, request, approval = self.prepare()
        with self.assertRaises(ApprovalError) as caught:
            self.service.execute_request(request, "apr-missing")
        self.assertEqual(str(caught.exception), EC_APPROVAL_MISSING)
        self.assertEqual(self.executor_calls, [])
        self.assertEqual(
            self.service.get_execution(request.request_id, 123)["status"], "CREATED"
        )
        self.assertEqual(
            self.service.get_approval(approval.approval_id)["status"], "ACTIVE"
        )

    def test_executor_exception_fails_closed_without_leaking_message(self):
        self.executor_behavior = "raise"
        task_id, request, approval = self.prepare()
        result = self.service.execute_request(request, approval.approval_id)
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.error, EC_EXECUTOR_FAILURE)
        self.assertNotIn("secret-value", result.summary)
        self.assertNotIn("secret-value", result.error)
        self.assertEqual(self.service.get_task(task_id, 123)["status"], "BLOCKED")
        self.assertEqual(
            self.service.get_execution(request.request_id, 123)["status"], "BLOCKED"
        )

    def test_malformed_and_wrong_request_evidence_fail_closed(self):
        cases = [
            ("invalid_object", EC_INVALID_EVIDENCE),
            ("wrong_request", EC_INVALID_EVIDENCE),
        ]
        for index, (behavior, expected_code) in enumerate(cases):
            with self.subTest(behavior=behavior):
                self.executor_behavior = behavior
                task_id, request, approval = self.prepare(
                    request_id=f"req-mal-{index}",
                    idempotency_key=f"idem-mal-{index}",
                    approval_id=f"apr-mal-{index}",
                )
                result = self.service.execute_request(request, approval.approval_id)
                self.assertEqual(result.status, "BLOCKED")
                self.assertEqual(result.error, expected_code)
                self.assertEqual(self.service.get_task(task_id, 123)["status"], "BLOCKED")
                self.assertEqual(self.service.list_evidence(task_id, 123)[0]["status"], "BLOCKED")

    def test_missing_executor_fails_closed(self):
        task_id, request, approval = self.prepare()
        service = UATTaskService(
            self.store,
            executor=None,
            clock=self.clock,
            principal_provider=lambda: self.principal,
            project_policy=AllowTestProjectPolicy(),
        )
        result = service.execute_request(request, approval.approval_id)
        self.assertEqual(result.status, "BLOCKED")
        self.assertEqual(result.error, EC_NO_EXECUTION_BACKEND)
        self.assertEqual(self.executor_calls, [])
        self.assertEqual(service.get_task(task_id, 123)["status"], "BLOCKED")

    def test_unauthorized_approver_is_rejected(self):
        task_id = self.make_task()
        request = self.make_request(task_id)
        self.principal = Principal(
            user_id=789, chat_id=123, roles=frozenset({"owner"})
        )
        with self.assertRaises(AuthorizationError) as caught:
            self.service.approve_request(
                request, ttl_seconds=300, approval_id="apr-0001"
            )
        self.assertEqual(str(caught.exception), EC_UNAUTHORIZED_APPROVER)
        self.assertIsNone(self.store.get_approval("apr-0001"))

    def test_missing_or_broken_principal_provider_fails_closed(self):
        service = UATTaskService(
            self.store,
            executor=self._executor,
            clock=self.clock,
            principal_provider=None,
            project_policy=AllowTestProjectPolicy(),
        )
        with self.assertRaises(AuthorizationError) as caught:
            service.create_task("/workspace/project", "inspect safely")
        self.assertEqual(str(caught.exception), EC_NO_TRUSTED_IDENTITY_PROVIDER)

        def broken_provider():
            raise RuntimeError("provider secret detail")

        broken = UATTaskService(
            self.store,
            executor=self._executor,
            clock=self.clock,
            principal_provider=broken_provider,
            project_policy=AllowTestProjectPolicy(),
        )
        with self.assertRaises(AuthorizationError) as caught:
            broken.create_task("/workspace/project", "inspect safely")
        self.assertEqual(str(caught.exception), EC_NO_TRUSTED_IDENTITY_PROVIDER)
        self.assertNotIn("secret", str(caught.exception))

    def test_foreign_task_and_cross_chat_access_rejected(self):
        task_id, request, approval = self.prepare()
        self.principal = Principal(
            user_id=999, chat_id=123, roles=frozenset({"owner"})
        )
        with self.assertRaises(AuthorizationError):
            self.service.get_task(task_id, 123)
        with self.assertRaises(AuthorizationError):
            self.service.build_request(
                task_id, operation="INSPECT", instruction="read"
            )
        with self.assertRaises(AuthorizationError):
            self.service.approve_request(request)
        with self.assertRaises(AuthorizationError):
            self.service.execute_request(request, approval.approval_id)
        self.assertEqual(self.executor_calls, [])

        self.principal = Principal(
            user_id=456, chat_id=999, roles=frozenset({"owner"})
        )
        with self.assertRaises(AuthorizationError):
            self.service.get_task(task_id, 123)
        self.assertIsNone(self.service.get_task(task_id, 999))

    def test_project_policy_default_and_registry_denials(self):
        task_id, request, approval = self.prepare()
        policies = [
            ("default_none", None),
            (
                "unregistered",
                RegistryPolicyFixture(
                    registered=False,
                    execution_enabled=True,
                    allowed_paths=("/workspace/project",),
                ),
            ),
            (
                "execution_disabled",
                RegistryPolicyFixture(
                    registered=True,
                    execution_enabled=False,
                    allowed_paths=("/workspace/project",),
                ),
            ),
            (
                "empty_allowed_paths",
                RegistryPolicyFixture(
                    registered=True, execution_enabled=True, allowed_paths=()
                ),
            ),
            (
                "path_not_allowed",
                RegistryPolicyFixture(
                    registered=True,
                    execution_enabled=True,
                    allowed_paths=("/workspace/other",),
                ),
            ),
            ("policy_exception", BrokenTestProjectPolicy()),
        ]
        for name, policy in policies:
            with self.subTest(case=name):
                service = UATTaskService(
                    self.store,
                    executor=self._executor,
                    clock=self.clock,
                    principal_provider=lambda: self.principal,
                    project_policy=policy,
                )
                with self.assertRaises(ProjectAccessDenied) as caught:
                    service.execute_request(request, approval.approval_id)
                self.assertEqual(str(caught.exception), EC_PROJECT_ACCESS_DENIED)
                self.assertNotIn("secret-value", str(caught.exception))
                self.assertEqual(self.executor_calls, [])
                self.assertEqual(
                    self.service.get_execution(request.request_id, 123)["status"],
                    "CREATED",
                )
                self.assertEqual(
                    self.service.get_approval(approval.approval_id)["status"],
                    "ACTIVE",
                )

    def test_terminal_task_rejects_new_execution_but_allows_replay(self):
        task_id = self.make_task()
        first = self.make_request(
            task_id, request_id="req-0001", idempotency_key="idem-0001"
        )
        second = self.make_request(
            task_id,
            instruction="Second read-only instruction",
            request_id="req-0002",
            idempotency_key="idem-0002",
        )
        approval = self.service.approve_request(
            first, ttl_seconds=300, approval_id="apr-0001"
        )
        result = self.service.execute_request(first, approval.approval_id)
        self.assertEqual(result.status, "SUCCEEDED")

        replay = self.service.execute_request(first, approval.approval_id)
        self.assertEqual(replay.status, "SUCCEEDED")
        self.assertTrue(replay.replayed)

        with self.assertRaises(ExecutionDenied) as caught:
            self.service.build_request(
                task_id,
                operation="INSPECT",
                instruction="New request on terminal task",
                request_id="req-0003",
                idempotency_key="idem-0003",
            )
        self.assertEqual(str(caught.exception), EC_STATE_TERMINAL)
        with self.assertRaises(ExecutionDenied) as caught:
            self.service.execute_request(second, approval.approval_id)
        self.assertEqual(str(caught.exception), EC_STATE_TERMINAL)
        self.assertEqual(self.executor_calls, [first.request_id])
        self.assertEqual(
            self.service.get_execution(second.request_id, 123)["status"], "CREATED"
        )

    def test_finalize_failure_rolls_back_atomically(self):
        task_id, request, approval = self.prepare()
        now_iso = self.clock.current.isoformat()
        outcome, _ = self.store.consume_approval_and_claim(
            request.request_id,
            request.idempotency_key,
            request.request_hash,
            approval.approval_id,
            task_id,
            123,
            now_iso,
        )
        self.assertEqual(outcome, "CLAIMED")

        def injected_failure(*args, **kwargs):
            raise RuntimeError("injected evidence write failure")

        self.store._write_evidence_row = injected_failure
        try:
            with self.assertRaises(RuntimeError):
                self.store.finalize_execution(
                    request.request_id,
                    task_id,
                    123,
                    "SUCCEEDED",
                    '{"status": "SUCCEEDED"}',
                    "DONE",
                    "ok",
                    None,
                    now_iso,
                )
        finally:
            del self.store._write_evidence_row

        execution = self.store.get_execution(request.request_id, 123)
        self.assertEqual(execution["status"], "STARTED")
        self.assertIsNone(execution["evidence_json"])
        self.assertEqual(self.store.list_evidence(task_id, 123), [])
        self.assertEqual(self.store.get(task_id, 123)["status"], "APPROVED")

    def test_concurrent_execution_runs_executor_once(self):
        task_id, request, approval = self.prepare()
        barrier = threading.Barrier(2)
        lock = threading.Lock()
        outcomes = []
        unexpected = []

        def worker():
            barrier.wait(timeout=5)
            try:
                evidence = self.service.execute_request(request, approval.approval_id)
                with lock:
                    outcomes.append(("ok", evidence.status, evidence.replayed))
            except ApprovalError as exc:
                with lock:
                    outcomes.append(("approval_error", str(exc), None))
            except Exception as exc:  # pragma: no cover - failure path
                with lock:
                    unexpected.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        self.assertEqual(unexpected, [])
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(self.executor_calls, [request.request_id])
        allowed_approval_codes = {
            EC_APPROVAL_MISSING,
            EC_APPROVAL_USED,
            EC_APPROVAL_EXPIRED,
            EC_APPROVAL_MISMATCH,
        }
        for outcome in outcomes:
            if outcome[0] == "approval_error":
                self.assertIn(outcome[1], allowed_approval_codes)
        self.assertIn(("ok", "SUCCEEDED", False), outcomes)
        self.assertEqual(len(self.service.list_evidence(task_id, 123)), 1)
        self.assertEqual(
            self.service.get_approval(approval.approval_id)["status"], "CONSUMED"
        )
        self.assertEqual(self.service.get_task(task_id, 123)["status"], "DONE")

    def test_direct_store_cannot_bypass_approval(self):
        for removed in (
            "claim_execution",
            "consume_approval",
            "finish_execution",
            "save_evidence",
        ):
            self.assertFalse(hasattr(self.store, removed), removed)
        task_id = self.make_task()
        request = self.make_request(
            task_id, request_id="req-0001", idempotency_key="idem-0001"
        )
        self.assertEqual(
            self.service.get_execution(request.request_id, 123)["status"], "CREATED"
        )
        direct = ExecutionRequest(
            request_id="req-direct",
            idempotency_key="idem-direct",
            task_id=task_id,
            chat_id=123,
            user_id=456,
            project_dir="/workspace/project",
            operation="INSPECT",
            mutates_workspace=False,
            instruction="direct store attempt",
        )
        row = self.store.register_execution_request(
            direct.request_id,
            direct.idempotency_key,
            direct.task_id,
            direct.chat_id,
            direct.request_hash,
            canonical_json(direct.to_dict()),
        )
        self.assertEqual(row["status"], "CREATED")
        now_iso = self.clock.current.isoformat()
        finalized = self.store.finalize_execution(
            direct.request_id,
            task_id,
            123,
            "SUCCEEDED",
            canonical_json({"status": "SUCCEEDED"}),
            "DONE",
            "ok",
            None,
            now_iso,
        )
        self.assertFalse(finalized)
        self.assertIsNone(
            self.store.get_execution(direct.request_id, 123)["evidence_json"]
        )
        outcome, claimed = self.store.consume_approval_and_claim(
            direct.request_id,
            direct.idempotency_key,
            direct.request_hash,
            "apr-fake",
            task_id,
            123,
            now_iso,
        )
        self.assertEqual(outcome, "DENIED")
        self.assertIsNone(claimed)
        self.assertEqual(
            self.store.get_execution(direct.request_id, 123)["status"], "CREATED"
        )
        self.assertEqual(self.store.get(task_id, 123)["status"], "AWAITING_APPROVAL")
        self.assertEqual(self.store.list_evidence(task_id, 123), [])

    def test_recover_task_recovers_started_execution_to_hold(self):
        task_id, request, approval = self.prepare()
        now_iso = self.clock.current.isoformat()
        outcome, _ = self.store.consume_approval_and_claim(
            request.request_id,
            request.idempotency_key,
            request.request_hash,
            approval.approval_id,
            task_id,
            123,
            now_iso,
        )
        self.assertEqual(outcome, "CLAIMED")
        summary = self.service.recover_task(task_id, 123)
        self.assertEqual(summary["status"], "HOLD")
        self.assertEqual(summary["executions_recovered"], [request.request_id])
        self.assertEqual(summary["approvals_revoked"], [])
        execution = self.service.get_execution(request.request_id, 123)
        self.assertEqual(execution["status"], "HOLD")
        self.assertIsNotNone(execution["evidence_json"])
        evidence_rows = self.service.list_evidence(task_id, 123)
        self.assertEqual(len(evidence_rows), 1)
        self.assertEqual(evidence_rows[0]["status"], "HOLD")
        stored_evidence = json.loads(evidence_rows[0]["evidence_json"])
        self.assertEqual(stored_evidence["error"], EC_RECOVERY_REQUIRED)
        task = self.service.get_task(task_id, 123)
        self.assertEqual(task["status"], "HOLD")
        self.assertEqual(task["error"], EC_RECOVERY_REQUIRED)

        replay = self.service.execute_request(request, approval.approval_id)
        self.assertEqual(replay.status, "HOLD")
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.error, EC_RECOVERY_REQUIRED)
        self.assertEqual(self.executor_calls, [])

    def test_recover_task_holds_queued_approved_and_waiting_tasks(self):
        queued_task = self.service.create_task("/workspace/project", "queued task")
        queue_summary = self.service.recover_task(queued_task, 123)
        self.assertEqual(queue_summary["status"], "HOLD")
        self.assertEqual(queue_summary["approvals_revoked"], [])
        self.assertEqual(
            self.service.get_task(queued_task, 123)["status"], "HOLD"
        )

        approved_task = self.service.create_task("/workspace/project", "approved task")
        approved_request = self.service.build_request(
            approved_task,
            operation="INSPECT",
            instruction="Read repository status safely",
            request_id="req-rec-2",
            idempotency_key="idem-rec-2",
        )
        approval = self.service.approve_request(
            approved_request, ttl_seconds=300, approval_id="apr-rec-2"
        )
        approved_summary = self.service.recover_task(approved_task, 123)
        self.assertEqual(approved_summary["status"], "HOLD")
        self.assertEqual(approved_summary["approvals_revoked"], [approval.approval_id])
        self.assertEqual(
            self.service.get_approval(approval.approval_id)["status"], "REVOKED"
        )
        self.assertEqual(
            self.service.get_task(approved_task, 123)["status"], "HOLD"
        )
        self.assertEqual(
            self.service.get_execution(approved_request.request_id, 123)["status"],
            "CREATED",
        )

        waiting_task = self.service.create_task("/workspace/project", "waiting task")
        self.service.build_request(
            waiting_task,
            operation="INSPECT",
            instruction="Read repository status safely",
            request_id="req-rec-3",
            idempotency_key="idem-rec-3",
        )
        waiting_summary = self.service.recover_task(waiting_task, 123)
        self.assertEqual(waiting_summary["status"], "HOLD")
        self.assertEqual(waiting_summary["approvals_revoked"], [])
        self.assertEqual(waiting_summary["executions_recovered"], [])
        self.assertEqual(
            self.service.get_task(waiting_task, 123)["status"], "HOLD"
        )

    def test_recover_task_rejects_foreign_task(self):
        task_id = self.make_task()
        self.principal = Principal(
            user_id=999, chat_id=123, roles=frozenset({"owner"})
        )
        with self.assertRaises(AuthorizationError):
            self.service.recover_task(task_id, 123)

    def test_finalize_task_update_failure_rolls_back_evidence(self):
        fake_task_id = "uat-fake-task"
        now_iso = self.clock.current.isoformat()
        expires = (self.clock.current + timedelta(seconds=300)).isoformat()
        rh = "b" * 64
        self.store.register_execution_request(
            "req-fake-task", "idem-fake-task", fake_task_id, 123, rh, "{}"
        )
        self.store.save_approval(
            "apr-fake-task", fake_task_id, 123, rh, "ACTIVE", expires, "{}"
        )
        outcome, _ = self.store.consume_approval_and_claim(
            "req-fake-task",
            "idem-fake-task",
            rh,
            "apr-fake-task",
            fake_task_id,
            123,
            now_iso,
        )
        self.assertEqual(outcome, "CLAIMED")
        with self.assertRaises(TaskStoreConflict):
            self.store.finalize_execution(
                "req-fake-task",
                fake_task_id,
                123,
                "SUCCEEDED",
                '{"ok":1}',
                "DONE",
                "ok",
                None,
                now_iso,
            )
        execution = self.store.get_execution("req-fake-task", 123)
        self.assertEqual(execution["status"], "STARTED")
        self.assertIsNone(execution["evidence_json"])
        self.assertEqual(self.store.list_evidence(fake_task_id, 123), [])

    def test_concurrent_finalize_execution_only_one_wins(self):
        task_id, request, approval = self.prepare()
        now_iso = self.clock.current.isoformat()
        outcome, _ = self.store.consume_approval_and_claim(
            request.request_id,
            request.idempotency_key,
            request.request_hash,
            approval.approval_id,
            task_id,
            123,
            now_iso,
        )
        self.assertEqual(outcome, "CLAIMED")
        evidence_json = canonical_json(
            {
                "request_id": request.request_id,
                "request_hash": request.request_hash,
                "status": "SUCCEEDED",
                "summary": "ok",
            }
        )
        barrier = threading.Barrier(2)
        lock = threading.Lock()
        results = []

        def worker():
            barrier.wait(timeout=5)
            finalized = self.store.finalize_execution(
                request.request_id,
                task_id,
                123,
                "SUCCEEDED",
                evidence_json,
                "DONE",
                "ok",
                None,
                now_iso,
            )
            with lock:
                results.append(finalized)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(self.service.list_evidence(task_id, 123)), 1)

    def test_concurrent_execution_with_executor_latency_runs_once(self):
        task_id, request, approval = self.prepare()
        calls = []

        def slow_executor(req):
            time.sleep(0.05)
            calls.append(req.request_id)
            return Evidence(
                request_id=req.request_id,
                request_hash=req.request_hash,
                status="SUCCEEDED",
                summary="ok",
            )

        svc = UATTaskService(
            self.store,
            executor=slow_executor,
            clock=self.clock,
            principal_provider=lambda: self.principal,
            project_policy=AllowTestProjectPolicy(),
        )
        barrier = threading.Barrier(2)
        lock = threading.Lock()
        results = []
        exceptions = []

        def worker():
            barrier.wait(timeout=5)
            try:
                result = svc.execute_request(request, approval.approval_id)
                with lock:
                    results.append(result)
            except Exception as exc:  # pragma: no cover - failure path
                with lock:
                    exceptions.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        self.assertEqual(exceptions, [])
        self.assertEqual(len(results), 2)
        self.assertEqual(
            sum(
                1
                for result in results
                if result.status == "SUCCEEDED" and result.replayed is False
            ),
            1,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(svc.list_evidence(task_id, 123)), 1)
        self.assertEqual(svc.get_task(task_id, 123)["status"], "DONE")

    def test_recover_task_raises_on_corrupted_request_json(self):
        task_id = self.make_task()
        now_iso = self.clock.current.isoformat()
        expires = (self.clock.current + timedelta(seconds=300)).isoformat()
        rh = "a" * 64
        self.store.register_execution_request(
            "req-corrupt", "idem-corrupt", task_id, 123, rh, "NOT JSON"
        )
        self.store.save_approval(
            "apr-corrupt", task_id, 123, rh, "ACTIVE", expires, "{}"
        )
        self.assertEqual(
            self.store.consume_approval_and_claim(
                "req-corrupt",
                "idem-corrupt",
                rh,
                "apr-corrupt",
                task_id,
                123,
                now_iso,
            )[0],
            "CLAIMED",
        )
        with self.assertRaises(ExecutionDenied) as caught:
            self.service.recover_task(task_id, 123)
        self.assertEqual(str(caught.exception), EC_RECOVERY_REQUIRED)

    def test_recover_task_recovers_multiple_started_executions(self):
        task_id = self.make_task()
        now_iso = self.clock.current.isoformat()
        req1 = self.service.build_request(
            task_id,
            operation="INSPECT",
            instruction="Read repository status safely",
            request_id="req-m1",
            idempotency_key="idem-m1",
        )
        req2 = self.service.build_request(
            task_id,
            operation="INSPECT",
            instruction="Read repository status safely",
            request_id="req-m2",
            idempotency_key="idem-m2",
        )
        apr1 = self.service.approve_request(
            req1, ttl_seconds=300, approval_id="apr-m1"
        )
        apr2 = self.service.approve_request(
            req2, ttl_seconds=300, approval_id="apr-m2"
        )
        self.assertEqual(
            self.store.consume_approval_and_claim(
                req1.request_id,
                req1.idempotency_key,
                req1.request_hash,
                apr1.approval_id,
                task_id,
                123,
                now_iso,
            )[0],
            "CLAIMED",
        )
        self.assertEqual(
            self.store.consume_approval_and_claim(
                req2.request_id,
                req2.idempotency_key,
                req2.request_hash,
                apr2.approval_id,
                task_id,
                123,
                now_iso,
            )[0],
            "CLAIMED",
        )
        summary = self.service.recover_task(task_id, 123)
        self.assertEqual(summary["status"], "HOLD")
        self.assertEqual(
            sorted(summary["executions_recovered"]),
            sorted([req1.request_id, req2.request_id]),
        )
        self.assertEqual(summary["approvals_revoked"], [])
        self.assertEqual(self.service.get_task(task_id, 123)["status"], "HOLD")

    def test_replay_of_invalid_stored_evidence_returns_hold(self):
        task_id, request, approval = self.prepare()
        now_iso = self.clock.current.isoformat()
        outcome, _ = self.store.consume_approval_and_claim(
            request.request_id,
            request.idempotency_key,
            request.request_hash,
            approval.approval_id,
            task_id,
            123,
            now_iso,
        )
        self.assertEqual(outcome, "CLAIMED")
        self.assertTrue(
            self.store.finalize_execution(
                request.request_id,
                task_id,
                123,
                "SUCCEEDED",
                "NOT JSON",
                "DONE",
                "ok",
                None,
                now_iso,
            )
        )
        result = self.service.execute_request(request, approval.approval_id)
        self.assertEqual(result.status, "HOLD")
        self.assertEqual(result.error, EC_RECOVERY_REQUIRED)
        self.assertFalse(result.replayed)

    def test_principal_provider_returns_non_principal_fails_closed(self):
        svc = UATTaskService(
            self.store,
            executor=self._executor,
            clock=self.clock,
            principal_provider=lambda: object(),
            project_policy=AllowTestProjectPolicy(),
        )
        with self.assertRaises(AuthorizationError) as caught:
            svc.create_task("/workspace/project", "x")
        self.assertEqual(str(caught.exception), EC_NO_TRUSTED_IDENTITY_PROVIDER)

    def test_principal_provider_chat_none_fails_closed(self):
        svc = UATTaskService(
            self.store,
            executor=self._executor,
            clock=self.clock,
            principal_provider=lambda: Principal(user_id=456, chat_id=None),
            project_policy=AllowTestProjectPolicy(),
        )
        with self.assertRaises(AuthorizationError) as caught:
            svc.create_task("/workspace/project", "x")
        self.assertEqual(str(caught.exception), EC_UNAUTHORIZED_APPROVER)

    def test_build_request_without_project_policy_remains_gated_at_execute(self):
        svc = UATTaskService(
            self.store,
            executor=self._executor,
            clock=self.clock,
            principal_provider=lambda: self.principal,
            project_policy=None,
        )
        task_id = svc.create_task("/workspace/project", "inspect safely")
        request = svc.build_request(
            task_id,
            operation="INSPECT",
            instruction="read",
            request_id="req-f15",
            idempotency_key="idem-f15",
        )
        approval = svc.approve_request(
            request, ttl_seconds=300, approval_id="apr-f15"
        )
        self.assertEqual(svc.get_task(task_id, 123)["status"], "APPROVED")
        with self.assertRaises(ProjectAccessDenied) as caught:
            svc.execute_request(request, approval.approval_id)
        self.assertEqual(str(caught.exception), EC_PROJECT_ACCESS_DENIED)
        self.assertEqual(self.executor_calls, [])
        self.assertEqual(
            svc.get_execution(request.request_id, 123)["status"], "CREATED"
        )
        self.assertEqual(svc.get_approval(approval.approval_id)["status"], "ACTIVE")

    def test_list_tasks_returns_owned_safe_rows(self):
        first = self.make_task(prompt="first inspect")
        second = self.make_task(prompt="second inspect")
        rows = self.service.list_tasks(123, 10)
        self.assertEqual({row["task_id"] for row in rows}, {first, second})
        for row in rows:
            self.assertEqual(
                set(row),
                {
                    "task_id",
                    "status",
                    "project_dir",
                    "session_id",
                    "created_at",
                    "updated_at",
                },
            )
            self.assertEqual(row["status"], "QUEUED")
            self.assertEqual(row["project_dir"], "/workspace/project")
            self.assertIsNone(row["session_id"])

    def test_list_tasks_rejects_wrong_chat_and_foreign_user(self):
        self.make_task()
        with self.assertRaises(AuthorizationError) as caught:
            self.service.list_tasks(999, 10)
        self.assertEqual(str(caught.exception), EC_UNAUTHORIZED_APPROVER)

        self.principal = Principal(
            user_id=999, chat_id=123, roles=frozenset({"owner"})
        )
        with self.assertRaises(AuthorizationError) as caught:
            self.service.list_tasks(123, 10)
        self.assertEqual(str(caught.exception), EC_UNAUTHORIZED_APPROVER)

    def test_list_tasks_missing_principal_denied(self):
        service = UATTaskService(
            self.store,
            executor=None,
            clock=self.clock,
            principal_provider=None,
            project_policy=AllowTestProjectPolicy(),
        )
        with self.assertRaises(AuthorizationError) as caught:
            service.list_tasks(123, 10)
        self.assertEqual(str(caught.exception), EC_NO_TRUSTED_IDENTITY_PROVIDER)

    def test_list_tasks_rejects_invalid_limit(self):
        self.make_task()
        for limit in (0, -1, "10", 1.5, True, None):
            with self.subTest(limit=limit):
                with self.assertRaises(ValidationError):
                    self.service.list_tasks(123, limit)


if __name__ == "__main__":
    unittest.main()
