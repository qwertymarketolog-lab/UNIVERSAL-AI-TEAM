"""Approval-gated UAT task service for the Telegram bot (Stage B1.1).

Mutation execution stays disabled. Execute requires a trusted Principal,
an injected project-access policy, a valid active approval consumed atomically
with execution claim, and a single atomic finalization transaction.
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from integrations.shared.execution_contracts import (
    Approval,
    ApprovalError,
    ApprovalScope,
    AuthorizationError,
    ContractError,
    EC_APPROVAL_EXPIRED,
    EC_APPROVAL_MISMATCH,
    EC_APPROVAL_MISSING,
    EC_APPROVAL_USED,
    EC_EXECUTOR_FAILURE,
    EC_INVALID_EVIDENCE,
    EC_MUTATION_DENIED,
    EC_NO_EXECUTION_BACKEND,
    EC_NO_TRUSTED_IDENTITY_PROVIDER,
    EC_PROJECT_ACCESS_DENIED,
    EC_RECOVERY_REQUIRED,
    EC_STATE_IN_PROGRESS,
    EC_STATE_TERMINAL,
    EC_UNAUTHORIZED_APPROVER,
    Evidence,
    ExecutionDenied,
    ExecutionRequest,
    IdempotencyConflict,
    Principal,
    ProjectAccessDenied,
    Task,
    ValidationError,
    canonical_json,
)

try:
    from task_store import TaskStore, TaskStoreConflict
except ImportError:  # pragma: no cover - package-style import fallback
    from integrations.telegram_bot.task_store import TaskStore, TaskStoreConflict


MAX_APPROVAL_TTL_SECONDS = 24 * 60 * 60
TERMINAL_TASK_STATUSES = frozenset({"DONE", "FAILED", "BLOCKED", "HOLD"})
IN_PROGRESS_TASK_STATUSES = frozenset({"EXECUTING", "RUNNING"})
LIVE_TASK_STATUSES = frozenset({"QUEUED", "AWAITING_APPROVAL", "APPROVED"})
_TASK_STATUS_FOR_EVIDENCE = {
    "SUCCEEDED": "DONE",
    "FAILED": "FAILED",
    "BLOCKED": "BLOCKED",
    "HOLD": "HOLD",
}


class UATTaskService:
    """Secure orchestration layer between Telegram tasks and execution backends.

    principal_provider and project_policy are required for execution. When no
    principal_provider is configured, every operation fails closed. When no
    project_policy is configured, fresh execution requests are denied.
    """

    def __init__(
        self,
        store: TaskStore,
        executor: Any = None,
        clock: Any = None,
        principal_provider: Any = None,
        project_policy: Any = None,
    ) -> None:
        if not isinstance(store, TaskStore):
            raise ValidationError("store must be a TaskStore")
        if executor is not None and not callable(executor):
            raise ValidationError("executor must be callable or None")
        if clock is not None and not callable(clock):
            raise ValidationError("clock must be callable or None")
        if principal_provider is not None and not callable(principal_provider):
            raise ValidationError("principal_provider must be callable or None")
        if project_policy is not None:
            authorize = getattr(project_policy, "authorize", None)
            if not callable(authorize) and not callable(project_policy):
                raise ValidationError("project_policy must expose authorize()")
        self.store = store
        self.executor = executor
        self.clock = clock
        self.principal_provider = principal_provider
        self.project_policy = project_policy

    # ------------------------------------------------------------------ identity
    def _principal(self) -> Principal:
        provider = self.principal_provider
        if provider is None:
            raise AuthorizationError(EC_NO_TRUSTED_IDENTITY_PROVIDER)
        try:
            principal = provider()
        except Exception as exc:
            raise AuthorizationError(EC_NO_TRUSTED_IDENTITY_PROVIDER) from exc
        if not isinstance(principal, Principal):
            raise AuthorizationError(EC_NO_TRUSTED_IDENTITY_PROVIDER)
        return principal

    @staticmethod
    def _require_chat(principal: Principal) -> int:
        if principal.chat_id is None:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        return principal.chat_id

    @staticmethod
    def _require_owner(principal: Principal, task: Task) -> None:
        if principal.chat_id is None or principal.chat_id != task.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        if principal.user_id != task.user_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)

    @staticmethod
    def _require_request_principal(principal: Principal, request: ExecutionRequest) -> None:
        if principal.chat_id is None or principal.chat_id != request.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        if principal.user_id != request.user_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)

    # --------------------------------------------------------------------- clock
    def _now(self) -> datetime:
        if self.clock is None:
            now = datetime.now(timezone.utc)
        else:
            now = self.clock()
        if not isinstance(now, datetime):
            raise ValidationError("clock must return a datetime")
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValidationError("clock must return a timezone-aware datetime")
        return now.astimezone(timezone.utc)

    @staticmethod
    def _format_timestamp(value: datetime) -> str:
        return value.astimezone(timezone.utc).isoformat()

    # ------------------------------------------------------------------ validation
    @staticmethod
    def _validate_ttl(ttl_seconds: int) -> int:
        if type(ttl_seconds) is not int:
            raise ValidationError("ttl_seconds must be an integer")
        if ttl_seconds < 1 or ttl_seconds > MAX_APPROVAL_TTL_SECONDS:
            raise ValidationError(
                f"ttl_seconds must be between 1 and {MAX_APPROVAL_TTL_SECONDS}"
            )
        return ttl_seconds

    @staticmethod
    def _validate_request(request: ExecutionRequest) -> ExecutionRequest:
        if not isinstance(request, ExecutionRequest):
            raise ValidationError("request must be an ExecutionRequest")
        try:
            return ExecutionRequest.from_dict(request.to_dict())
        except ContractError:
            raise
        except Exception as exc:
            raise ValidationError("invalid execution request") from exc

    @staticmethod
    def _validate_approval_id(approval_id: str) -> str:
        if type(approval_id) is not str or not approval_id:
            raise ValidationError("approval_id must be a non-empty string")
        return approval_id

    def _load_task(self, task_id: str, chat_id: int, principal: Principal) -> Task:
        row = self.store.get(task_id, chat_id)
        if row is None:
            raise ExecutionDenied("task not found in this chat")
        try:
            task = Task(
                task_id=row["task_id"],
                chat_id=row["chat_id"],
                user_id=row["user_id"],
                project_dir=row["project_dir"],
                prompt=row["prompt"],
                status=row["status"],
            )
        except ContractError as exc:
            raise ExecutionDenied("stored task contract is invalid") from exc
        self._require_owner(principal, task)
        return task

    @staticmethod
    def _ensure_live_state(task: Task) -> None:
        if task.status in TERMINAL_TASK_STATUSES:
            raise ExecutionDenied(EC_STATE_TERMINAL)
        if task.status in IN_PROGRESS_TASK_STATUSES:
            raise ExecutionDenied(EC_STATE_IN_PROGRESS)
        if task.status not in LIVE_TASK_STATUSES:
            raise ExecutionDenied("task status does not allow execution")

    def _authorize_project(self, request: ExecutionRequest) -> None:
        policy = self.project_policy
        if policy is None:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
        authorize = getattr(policy, "authorize", None)
        try:
            if callable(authorize):
                authorize(request)
            else:
                policy(request)
        except ProjectAccessDenied:
            raise
        except Exception as exc:
            raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED) from exc

    # ----------------------------------------------------------------- task create
    def create_task(self, project_dir: str, prompt: str) -> str:
        principal = self._principal()
        chat_id = self._require_chat(principal)
        validated = Task(
            task_id="uat-validation",
            chat_id=chat_id,
            user_id=principal.user_id,
            project_dir=project_dir,
            prompt=prompt,
            status="QUEUED",
        )
        task_id = self.store.create(
            chat_id,
            principal.user_id,
            validated.project_dir,
            validated.prompt,
            status="QUEUED",
        )
        stored = Task(
            task_id=task_id,
            chat_id=chat_id,
            user_id=principal.user_id,
            project_dir=validated.project_dir,
            prompt=validated.prompt,
            status="QUEUED",
        )
        self.store.set_task_contract(task_id, chat_id, canonical_json(stored.to_dict()))
        return task_id

    # -------------------------------------------------------------- request build
    def build_request(
        self,
        task_id: str,
        *,
        operation: str,
        instruction: str,
        idempotency_key: str | None = None,
        request_id: str | None = None,
        mutates_workspace: bool = False,
        timeout_seconds: int = 300,
    ) -> ExecutionRequest:
        principal = self._principal()
        chat_id = self._require_chat(principal)
        if mutates_workspace:
            raise ExecutionDenied(EC_MUTATION_DENIED)
        task = self._load_task(task_id, chat_id, principal)
        self._ensure_live_state(task)
        request = ExecutionRequest(
            request_id=request_id if request_id is not None else "req-" + uuid.uuid4().hex[:16],
            idempotency_key=(
                idempotency_key
                if idempotency_key is not None
                else "idem-" + uuid.uuid4().hex[:16]
            ),
            task_id=task.task_id,
            chat_id=task.chat_id,
            user_id=task.user_id,
            project_dir=task.project_dir,
            operation=operation,
            mutates_workspace=False,
            instruction=instruction,
            timeout_seconds=timeout_seconds,
        )
        if request.is_mutation():
            raise ExecutionDenied(EC_MUTATION_DENIED)
        existing = self.store.get_execution(request.request_id, chat_id=request.chat_id)
        try:
            row = self.store.register_execution_request(
                request.request_id,
                request.idempotency_key,
                request.task_id,
                request.chat_id,
                request.request_hash,
                canonical_json(request.to_dict()),
            )
        except TaskStoreConflict as exc:
            raise IdempotencyConflict(str(exc)) from exc
        try:
            stored = ExecutionRequest.from_dict(json.loads(row["request_json"]))
        except Exception as exc:
            raise IdempotencyConflict("stored request identity is invalid") from exc
        if (
            stored.request_id != request.request_id
            or stored.idempotency_key != request.idempotency_key
            or stored.request_hash != request.request_hash
            or stored.task_id != request.task_id
            or stored.chat_id != request.chat_id
        ):
            raise IdempotencyConflict(
                "request_id or idempotency_key was reused with different content"
            )
        if row["status"] == "CREATED" and existing is None:
            current = self.store.get(task_id, chat_id)
            if current is not None and current["status"] in LIVE_TASK_STATUSES:
                self.store.update(task_id, status="AWAITING_APPROVAL")
        return request

    # -------------------------------------------------------------------- approve
    def approve_request(
        self,
        request: ExecutionRequest,
        *,
        ttl_seconds: int = 300,
        approval_id: str | None = None,
    ) -> Approval:
        request = self._validate_request(request)
        if request.is_mutation():
            raise ExecutionDenied(EC_MUTATION_DENIED)
        self._validate_ttl(ttl_seconds)
        principal = self._principal()
        self._require_chat(principal)
        self._require_request_principal(principal, request)
        task = self._load_task(request.task_id, request.chat_id, principal)
        self._ensure_live_state(task)
        if (
            task.user_id != request.user_id
            or task.chat_id != request.chat_id
            or task.project_dir != request.project_dir
        ):
            raise ApprovalError("request scope does not match task")
        execution = self.store.get_execution(request.request_id, chat_id=request.chat_id)
        if execution is None:
            raise ExecutionDenied("execution request is not registered")
        if (
            execution["idempotency_key"] != request.idempotency_key
            or execution["request_hash"] != request.request_hash
            or execution["task_id"] != request.task_id
            or execution["chat_id"] != request.chat_id
        ):
            raise IdempotencyConflict(
                "request_id or idempotency_key was reused with different content"
            )
        if execution["status"] != "CREATED":
            raise ApprovalError(EC_APPROVAL_USED)
        now = self._now()
        expires = now + timedelta(seconds=ttl_seconds)
        granted_at = self._format_timestamp(now)
        expires_at = self._format_timestamp(expires)
        approval = Approval(
            approval_id=(
                approval_id
                if approval_id is not None
                else "apr-" + uuid.uuid4().hex[:16]
            ),
            request_hash=request.request_hash,
            scope=ApprovalScope.from_request(request),
            granted_by=principal.user_id,
            granted_at=granted_at,
            expires_at=expires_at,
        )
        try:
            self.store.save_approval(
                approval.approval_id,
                request.task_id,
                request.chat_id,
                request.request_hash,
                "ACTIVE",
                approval.expires_at,
                canonical_json(approval.to_dict()),
                created_at=granted_at,
            )
        except Exception as exc:
            raise ApprovalError(EC_APPROVAL_MISMATCH) from exc
        self.store.update(request.task_id, status="APPROVED")
        return approval

    # -------------------------------------------------------------------- execute
    def execute_request(
        self,
        request: ExecutionRequest,
        approval_id: str,
    ) -> Evidence:
        request = self._validate_request(request)
        if request.is_mutation():
            raise ExecutionDenied(EC_MUTATION_DENIED)
        approval_id = self._validate_approval_id(approval_id)
        principal = self._principal()
        self._require_chat(principal)
        self._require_request_principal(principal, request)
        task = self._load_task(request.task_id, request.chat_id, principal)
        if task.user_id != request.user_id or task.project_dir != request.project_dir:
            raise ExecutionDenied("request scope does not match task")
        execution = self.store.get_execution(request.request_id, chat_id=request.chat_id)
        if execution is None:
            raise ExecutionDenied("execution request is not registered")
        if (
            execution["idempotency_key"] != request.idempotency_key
            or execution["request_hash"] != request.request_hash
            or execution["task_id"] != request.task_id
            or execution["chat_id"] != request.chat_id
        ):
            raise IdempotencyConflict(
                "request_id or idempotency_key was reused with different content"
            )
        now = self._now()
        # Replay path is evaluated before terminal-state guards and policies.
        if execution["status"] != "CREATED":
            return self._result_for_existing_execution(request, execution, now)
        self._ensure_live_state(task)
        self._authorize_project(request)
        approval_row = self.store.get_approval(
            approval_id,
            chat_id=request.chat_id,
            task_id=request.task_id,
        )
        if approval_row is None:
            raise ApprovalError(EC_APPROVAL_MISSING)
        if approval_row["status"] != "ACTIVE":
            raise ApprovalError(EC_APPROVAL_USED)
        try:
            approval = Approval.from_dict(json.loads(approval_row["approval_json"]))
        except Exception as exc:
            raise ApprovalError(EC_APPROVAL_MISMATCH) from exc
        if (
            approval.approval_id != approval_id
            or approval.request_hash != request.request_hash
            or approval_row["request_hash"] != request.request_hash
            or not approval.scope.matches_request(request)
            or approval.granted_by != principal.user_id
        ):
            raise ApprovalError(EC_APPROVAL_MISMATCH)
        if approval.is_expired(now):
            raise ApprovalError(EC_APPROVAL_EXPIRED)
        now_iso = self._format_timestamp(now)
        try:
            outcome, row = self.store.consume_approval_and_claim(
                request.request_id,
                request.idempotency_key,
                request.request_hash,
                approval_id,
                request.task_id,
                request.chat_id,
                now_iso,
            )
        except TaskStoreConflict as exc:
            raise IdempotencyConflict(str(exc)) from exc
        if outcome == "DENIED":
            current_approval = self.store.get_approval(
                approval_id,
                chat_id=request.chat_id,
                task_id=request.task_id,
            )
            if current_approval is None:
                raise ApprovalError(EC_APPROVAL_MISSING)
            if current_approval["status"] != "ACTIVE":
                raise ApprovalError(EC_APPROVAL_USED)
            try:
                stored_approval = Approval.from_dict(
                    json.loads(current_approval["approval_json"])
                )
            except Exception as exc:
                raise ApprovalError(EC_APPROVAL_MISMATCH) from exc
            if stored_approval.is_expired(now):
                raise ApprovalError(EC_APPROVAL_EXPIRED)
            raise ApprovalError(EC_APPROVAL_MISMATCH)
        if outcome != "CLAIMED":
            return self._result_for_existing_execution(request, row, now)
        evidence = self._run_executor(request, now)
        finished_iso = self._format_timestamp(self._now())
        task_status = _TASK_STATUS_FOR_EVIDENCE[evidence.status]
        task_response = evidence.output if evidence.output is not None else evidence.summary
        finalized = self.store.finalize_execution(
            request.request_id,
            request.task_id,
            request.chat_id,
            evidence.status,
            canonical_json(evidence.to_dict()),
            task_status,
            task_response,
            evidence.error,
            finished_iso,
        )
        if finalized:
            return evidence
        current = self.store.get_execution(request.request_id, chat_id=request.chat_id)
        if current is not None and current["status"] != "STARTED":
            return self._result_for_existing_execution(request, current, self._now())
        return self._recovery_evidence(
            request,
            "execution finalization could not be confirmed; recovery required",
            {"fail_closed": True},
        )

    # ------------------------------------------------------------------- recovery
    def recover_task(self, task_id: str, chat_id: int) -> dict[str, Any]:
        principal = self._principal()
        self._require_chat(principal)
        if chat_id != principal.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        task = self._load_task(task_id, chat_id, principal)
        now_iso = self._format_timestamp(self._now())
        recovered: list[str] = []
        for execution in self.store.list_executions_for_task(task_id, chat_id):
            if execution["status"] != "STARTED":
                continue
            try:
                request = ExecutionRequest.from_dict(json.loads(execution["request_json"]))
            except Exception as exc:
                raise ExecutionDenied(EC_RECOVERY_REQUIRED) from exc
            if request.task_id != task_id or request.chat_id != chat_id:
                raise ExecutionDenied(EC_RECOVERY_REQUIRED)
            evidence = Evidence(
                request_id=request.request_id,
                request_hash=request.request_hash,
                status="HOLD",
                summary=(
                    "execution was interrupted; outcome is unknown and recovery "
                    "is required"
                ),
                error=EC_RECOVERY_REQUIRED,
                started_at=now_iso,
                finished_at=now_iso,
                metadata={"recovered": True},
            )
            finalized = self.store.finalize_execution(
                request.request_id,
                task_id,
                chat_id,
                "HOLD",
                canonical_json(evidence.to_dict()),
                "HOLD",
                evidence.summary,
                EC_RECOVERY_REQUIRED,
                now_iso,
            )
            if finalized:
                recovered.append(request.request_id)
        revoked = self.store.revoke_active_approvals(task_id, chat_id, now_iso)
        should_hold = task.status not in TERMINAL_TASK_STATUSES or bool(recovered)
        if should_hold:
            self.store.update(task_id, status="HOLD", error=EC_RECOVERY_REQUIRED)
        final_status = "HOLD" if should_hold else task.status
        return {
            "task_id": task_id,
            "status": final_status,
            "approvals_revoked": revoked,
            "executions_recovered": recovered,
        }

    # ------------------------------------------------------------------- helpers
    def _run_executor(self, request: ExecutionRequest, started: datetime) -> Evidence:
        started_iso = self._format_timestamp(started)
        if self.executor is None:
            return self._blocked_evidence(
                request,
                EC_NO_EXECUTION_BACKEND,
                "execution backend is not configured",
                started_iso,
            )
        try:
            result = self.executor(request)
        except Exception:
            return self._blocked_evidence(
                request,
                EC_EXECUTOR_FAILURE,
                "executor failed and execution was blocked",
                started_iso,
            )
        finished_iso = self._format_timestamp(self._now())
        if not isinstance(result, Evidence):
            return Evidence(
                request_id=request.request_id,
                request_hash=request.request_hash,
                status="BLOCKED",
                summary="executor returned invalid evidence",
                error=EC_INVALID_EVIDENCE,
                started_at=started_iso,
                finished_at=finished_iso,
                metadata={"fail_closed": True},
            )
        try:
            normalized = Evidence.from_dict(result.to_dict())
        except Exception:
            return Evidence(
                request_id=request.request_id,
                request_hash=request.request_hash,
                status="BLOCKED",
                summary="executor returned invalid evidence",
                error=EC_INVALID_EVIDENCE,
                started_at=started_iso,
                finished_at=finished_iso,
                metadata={"fail_closed": True},
            )
        if (
            normalized.request_id != request.request_id
            or normalized.request_hash != request.request_hash
            or normalized.replayed
        ):
            return Evidence(
                request_id=request.request_id,
                request_hash=request.request_hash,
                status="BLOCKED",
                summary="executor returned evidence for a different request",
                error=EC_INVALID_EVIDENCE,
                started_at=started_iso,
                finished_at=finished_iso,
                metadata={"fail_closed": True},
            )
        payload = normalized.to_dict()
        if payload["started_at"] is None:
            payload["started_at"] = started_iso
        if payload["finished_at"] is None:
            payload["finished_at"] = finished_iso
        payload["replayed"] = False
        try:
            return Evidence.from_dict(payload)
        except ContractError:
            return Evidence(
                request_id=request.request_id,
                request_hash=request.request_hash,
                status="BLOCKED",
                summary="executor returned invalid evidence",
                error=EC_INVALID_EVIDENCE,
                started_at=started_iso,
                finished_at=finished_iso,
                metadata={"fail_closed": True},
            )

    @staticmethod
    def _blocked_evidence(
        request: ExecutionRequest,
        code: str,
        summary: str,
        started_iso: str,
    ) -> Evidence:
        return Evidence(
            request_id=request.request_id,
            request_hash=request.request_hash,
            status="BLOCKED",
            summary=summary,
            error=code,
            started_at=started_iso,
            finished_at=started_iso,
            metadata={"fail_closed": True},
        )

    @staticmethod
    def _recovery_evidence(
        request: ExecutionRequest,
        summary: str,
        metadata: dict[str, Any],
    ) -> Evidence:
        return Evidence(
            request_id=request.request_id,
            request_hash=request.request_hash,
            status="HOLD",
            summary=summary,
            error=EC_RECOVERY_REQUIRED,
            metadata=metadata,
        )

    def _result_for_existing_execution(
        self,
        request: ExecutionRequest,
        execution: dict[str, Any] | None,
        now: datetime,
    ) -> Evidence:
        if execution is None:
            return self._recovery_evidence(
                request,
                "execution record is unavailable; recovery required",
                {"fail_closed": True},
            )
        status = execution.get("status")
        if status in {"SUCCEEDED", "FAILED", "BLOCKED", "HOLD"}:
            evidence_json = execution.get("evidence_json")
            if not evidence_json:
                return self._recovery_evidence(
                    request,
                    "stored outcome evidence is unavailable; recovery required",
                    {"fail_closed": True},
                )
            try:
                evidence = Evidence.from_dict(json.loads(evidence_json))
            except Exception:
                return self._recovery_evidence(
                    request,
                    "stored outcome evidence is invalid; recovery required",
                    {"fail_closed": True},
                )
            if (
                evidence.request_id != request.request_id
                or evidence.request_hash != request.request_hash
            ):
                return self._recovery_evidence(
                    request,
                    "stored outcome evidence does not match request; recovery required",
                    {"fail_closed": True},
                )
            payload = evidence.to_dict()
            payload["replayed"] = True
            payload["metadata"] = {**payload["metadata"], "replayed": True}
            return Evidence.from_dict(payload)
        if status == "STARTED":
            return self._recovery_evidence(
                request,
                "execution already started; outcome is unknown; recovery required",
                {"safe_stop": True},
            )
        return self._recovery_evidence(
            request,
            "execution state is unknown; recovery required",
            {"fail_closed": True},
        )

    # ---------------------------------------------------------------- read methods
    def get_task(self, task_id: str, chat_id: int) -> dict[str, Any] | None:
        principal = self._principal()
        self._require_chat(principal)
        if chat_id != principal.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        row = self.store.get(task_id, chat_id)
        if row is None:
            return None
        if row["user_id"] != principal.user_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        return row

    def list_tasks(self, chat_id: int, limit: int = 10) -> list[dict[str, Any]]:
        """Return owned task rows for chat_id after authenticated validation."""
        principal = self._principal()
        self._require_chat(principal)
        if chat_id != principal.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        if type(limit) is not int or limit < 1:
            raise ValidationError("limit must be an integer >= 1")
        capped = min(limit, 50)
        safe_rows: list[dict[str, Any]] = []
        for row in self.store.list_for_chat(chat_id, capped):
            task = self._load_task(row["task_id"], chat_id, principal)
            safe_rows.append(
                {
                    "task_id": task.task_id,
                    "status": row["status"],
                    "project_dir": task.project_dir,
                    "session_id": row.get("session_id"),
                    "created_at": row.get("created_at"),
                    "updated_at": row.get("updated_at"),
                }
            )
        return safe_rows

    def get_execution(self, request_id: str, chat_id: int) -> dict[str, Any] | None:
        principal = self._principal()
        self._require_chat(principal)
        if chat_id != principal.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        execution = self.store.get_execution(request_id, chat_id=chat_id)
        if execution is None:
            return None
        task = self._load_task(execution["task_id"], chat_id, principal)
        if task.user_id != principal.user_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        return execution

    def get_approval(
        self,
        approval_id: str,
        chat_id: int | None = None,
        task_id: str | None = None,
    ) -> dict[str, Any] | None:
        principal = self._principal()
        self._require_chat(principal)
        if chat_id is not None and chat_id != principal.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        approval = self.store.get_approval(
            approval_id,
            chat_id=principal.chat_id,
            task_id=task_id,
        )
        if approval is None:
            return None
        task = self._load_task(approval["task_id"], principal.chat_id, principal)
        if task.user_id != principal.user_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        return approval

    def list_evidence(self, task_id: str, chat_id: int) -> list[dict[str, Any]]:
        principal = self._principal()
        self._require_chat(principal)
        if chat_id != principal.chat_id:
            raise AuthorizationError(EC_UNAUTHORIZED_APPROVER)
        self._load_task(task_id, chat_id, principal)
        return self.store.list_evidence(task_id, chat_id)
