"""Strict execution contracts shared by the UAT control plane.

This module is intentionally pure standard library. It defines immutable,
canonical, fail-closed data contracts only; it performs no filesystem or
external execution and never enables mutation operations.
"""
from __future__ import annotations

import copy
import hashlib
import json
import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
OPERATION_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")

TASK_STATUSES = frozenset({
    "QUEUED",
    "AWAITING_APPROVAL",
    "APPROVED",
    "EXECUTING",
    "RUNNING",
    "DONE",
    "BLOCKED",
    "HOLD",
    "FAILED",
})
APPROVAL_STATUSES = frozenset({"ACTIVE", "CONSUMED", "REVOKED"})
EVIDENCE_STATUSES = frozenset({"SUCCEEDED", "FAILED", "BLOCKED", "HOLD"})
EXECUTION_STATUSES = frozenset({"CREATED", "STARTED", *EVIDENCE_STATUSES})
MUTATION_OPERATIONS = frozenset({
    "WRITE",
    "EDIT",
    "DELETE",
    "MUTATE",
    "EXECUTE",
    "COMMAND",
    "SHELL",
    "PATCH",
    "INSTALL",
    "COMMIT",
    "PUSH",
    "MERGE",
    "RESET",
    "CLEAN",
    "CHECKOUT",
    "SWITCH",
})

MAX_ID_LENGTH = 128
MAX_TEXT_LENGTH = 20_000
MAX_TIMEOUT_SECONDS = 86_400


class ContractError(Exception):
    """Base error for contract validation and service boundary failures."""


class ValidationError(ContractError):
    """A contract field or structure failed strict validation."""


class ApprovalError(ContractError):
    """An approval is missing, expired, already used, or does not match."""


class ExecutionDenied(ContractError):
    """Execution is denied by the control-plane safety boundary."""


class IdempotencyConflict(ContractError):
    """An idempotency key or request id was reused with different content."""


class AuthorizationError(ContractError):
    """A trusted principal is missing, invalid, or not authorized."""


class ProjectAccessDenied(ExecutionDenied):
    """Project registry or path containment policy denied the request."""


# Safe, non-secret error codes stored in evidence/task records.
EC_NO_TRUSTED_IDENTITY_PROVIDER = "NO_TRUSTED_IDENTITY_PROVIDER"
EC_UNAUTHORIZED_APPROVER = "UNAUTHORIZED_APPROVER"
EC_APPROVAL_MISSING = "APPROVAL_MISSING"
EC_APPROVAL_EXPIRED = "APPROVAL_EXPIRED"
EC_APPROVAL_USED = "APPROVAL_USED"
EC_APPROVAL_MISMATCH = "APPROVAL_MISMATCH"
EC_EXECUTOR_FAILURE = "EXECUTOR_FAILURE"
EC_INVALID_EVIDENCE = "INVALID_EVIDENCE"
EC_NO_EXECUTION_BACKEND = "NO_EXECUTION_BACKEND"
EC_MUTATION_DENIED = "MUTATION_DENIED"
EC_STATE_TERMINAL = "STATE_TERMINAL"
EC_STATE_IN_PROGRESS = "STATE_IN_PROGRESS"
EC_PROJECT_ACCESS_DENIED = "PROJECT_ACCESS_DENIED"
EC_RECOVERY_REQUIRED = "RECOVERY_REQUIRED"


@dataclass(frozen=True)
class Principal:
    """Trusted caller identity supplied only by an authenticated provider."""

    user_id: int
    chat_id: int | None = None
    roles: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        _validate_int(self.user_id, "user_id")
        if self.chat_id is not None:
            _validate_int(self.chat_id, "chat_id")
        if not isinstance(self.roles, frozenset):
            raise ValidationError("roles must be a frozenset")
        for role in self.roles:
            if type(role) is not str or not role:
                raise ValidationError("roles must contain non-empty strings")

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "chat_id": self.chat_id,
            "roles": sorted(self.roles),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Principal":
        mapping = _require_mapping(data, "Principal")
        fields = {"user_id", "chat_id", "roles"}
        _require_exact_fields(mapping, name="Principal", required=fields)
        roles = mapping["roles"]
        if not isinstance(roles, list):
            raise ValidationError("roles must be a list")
        return cls(
            user_id=mapping["user_id"],
            chat_id=mapping["chat_id"],
            roles=frozenset(roles),
        )


@runtime_checkable
class ProjectAccessPolicy(Protocol):
    """Injected project-registry/path policy enforced before execution.

    Production wiring must resolve the project through the host-adapter
    Project Registry (fail-closed enrollment, execution_enabled and
    allowed_paths) and check containment with require_path_contained.
    The service itself defaults to deny when no policy is injected.
    """

    def authorize(self, request: ExecutionRequest) -> None:
        """Raise ProjectAccessDenied when the project or path is denied."""


def require_path_contained(root: str, candidate: str) -> None:
    """Require candidate to resolve inside root, including symlink resolution."""
    root_text = _validate_str(root, "root", max_length=4096)
    candidate_text = _validate_str(candidate, "candidate", max_length=4096)
    if "\\" in root_text or "\\" in candidate_text:
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
    root_path = Path(root_text)
    candidate_path = Path(candidate_text)
    if not root_path.is_absolute() or not candidate_path.is_absolute():
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
    if any(part == ".." for part in candidate_path.parts):
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
    try:
        resolved_root = root_path.resolve(strict=True)
    except OSError as exc:
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED) from exc
    if not resolved_root.is_dir():
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)
    try:
        resolved_candidate = candidate_path.resolve(strict=False)
    except OSError as exc:
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED) from exc
    try:
        resolved_candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED) from exc


def canonical_json(value: Any) -> str:
    """Serialize a JSON value deterministically, rejecting NaN/Infinity."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _sha256_canonical(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValidationError(f"{name} must be an object")
    return value


def _require_exact_fields(
    data: Mapping[str, Any],
    *,
    name: str,
    required: set[str],
    optional: set[str] | None = None,
) -> None:
    allowed = required | (optional or set())
    unknown = set(data) - allowed
    if unknown:
        raise ValidationError(f"{name} has unknown fields: {', '.join(sorted(unknown))}")
    missing = required - set(data)
    if missing:
        raise ValidationError(f"{name} is missing fields: {', '.join(sorted(missing))}")


def _validate_str(value: Any, name: str, *, max_length: int = MAX_TEXT_LENGTH,
                  allow_empty: bool = False) -> str:
    if type(value) is not str:
        raise ValidationError(f"{name} must be a string")
    if not allow_empty and not value.strip():
        raise ValidationError(f"{name} must not be empty")
    if len(value) > max_length:
        raise ValidationError(f"{name} exceeds maximum length of {max_length}")
    if "\x00" in value:
        raise ValidationError(f"{name} must not contain NUL characters")
    return value


def _validate_id(value: Any, name: str) -> str:
    text = _validate_str(value, name, max_length=MAX_ID_LENGTH)
    if not ID_PATTERN.fullmatch(text):
        raise ValidationError(f"{name} has an invalid format")
    return text


def _validate_int(value: Any, name: str) -> int:
    if type(value) is not int:
        raise ValidationError(f"{name} must be an integer")
    return value


def _validate_bool(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise ValidationError(f"{name} must be a boolean")
    return value


def _validate_operation(value: Any, name: str = "operation") -> str:
    text = _validate_str(value, name, max_length=64)
    if not OPERATION_PATTERN.fullmatch(text):
        raise ValidationError(f"{name} must be an uppercase operation token")
    return text


def _validate_hash(value: Any, name: str = "request_hash") -> str:
    text = _validate_str(value, name, max_length=64)
    if not HASH_PATTERN.fullmatch(text):
        raise ValidationError(f"{name} must be a lowercase SHA-256 hex digest")
    return text


def _validate_project_dir(value: Any) -> str:
    text = _validate_str(value, "project_dir", max_length=4096)
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValidationError("project_dir must not contain control characters")
    if "\\" in text:
        raise ValidationError("project_dir must use POSIX separators")
    if not text.startswith("/"):
        raise ValidationError("project_dir must be an absolute POSIX path")
    if text == "/":
        raise ValidationError("project_dir must not be the filesystem root")
    if posixpath.normpath(text) != text:
        raise ValidationError("project_dir must be normalized and contain no '..'")
    if ".." in text.split("/"):
        raise ValidationError("project_dir must not contain parent traversal")
    return text


def parse_utc_timestamp(value: Any, name: str) -> datetime:
    """Parse an aware ISO-8601 timestamp and normalize it to UTC."""
    text = _validate_str(value, name, max_length=64)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"{name} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValidationError(f"{name} must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _validate_timestamp(value: Any, name: str) -> str:
    parse_utc_timestamp(value, name)
    return _validate_str(value, name, max_length=64)


@dataclass(frozen=True)
class Task:
    """Strict snapshot of a task owned by the UAT control plane."""

    task_id: str
    chat_id: int
    user_id: int
    project_dir: str
    prompt: str
    status: str = "QUEUED"

    def __post_init__(self) -> None:
        _validate_id(self.task_id, "task_id")
        _validate_int(self.chat_id, "chat_id")
        _validate_int(self.user_id, "user_id")
        _validate_project_dir(self.project_dir)
        _validate_str(self.prompt, "prompt")
        status = _validate_str(self.status, "status", max_length=64)
        if status not in TASK_STATUSES:
            raise ValidationError(f"status must be one of: {', '.join(sorted(TASK_STATUSES))}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "chat_id": self.chat_id,
            "user_id": self.user_id,
            "project_dir": self.project_dir,
            "prompt": self.prompt,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Task":
        mapping = _require_mapping(data, "Task")
        fields = {"task_id", "chat_id", "user_id", "project_dir", "prompt", "status"}
        _require_exact_fields(mapping, name="Task", required=fields)
        return cls(**{key: mapping[key] for key in fields})


@dataclass(frozen=True)
class ApprovalScope:
    """Limits an approval to one task, conversation, project and operation."""

    task_id: str
    chat_id: int
    user_id: int
    project_dir: str
    operation: str
    mutates_workspace: bool = False

    def __post_init__(self) -> None:
        _validate_id(self.task_id, "task_id")
        _validate_int(self.chat_id, "chat_id")
        _validate_int(self.user_id, "user_id")
        _validate_project_dir(self.project_dir)
        _validate_operation(self.operation)
        _validate_bool(self.mutates_workspace, "mutates_workspace")
        if self.mutates_workspace:
            raise ValidationError("mutation approval scopes are disabled")

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "chat_id": self.chat_id,
            "user_id": self.user_id,
            "project_dir": self.project_dir,
            "operation": self.operation,
            "mutates_workspace": self.mutates_workspace,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ApprovalScope":
        mapping = _require_mapping(data, "ApprovalScope")
        fields = {
            "task_id",
            "chat_id",
            "user_id",
            "project_dir",
            "operation",
            "mutates_workspace",
        }
        _require_exact_fields(mapping, name="ApprovalScope", required=fields)
        return cls(**{key: mapping[key] for key in fields})

    @classmethod
    def from_request(cls, request: "ExecutionRequest") -> "ApprovalScope":
        if not isinstance(request, ExecutionRequest):
            raise ValidationError("request must be an ExecutionRequest")
        return cls(
            task_id=request.task_id,
            chat_id=request.chat_id,
            user_id=request.user_id,
            project_dir=request.project_dir,
            operation=request.operation,
            mutates_workspace=request.mutates_workspace,
        )

    def matches_request(self, request: "ExecutionRequest") -> bool:
        if not isinstance(request, ExecutionRequest):
            return False
        return (
            self.task_id == request.task_id
            and self.chat_id == request.chat_id
            and self.user_id == request.user_id
            and self.project_dir == request.project_dir
            and self.operation == request.operation
            and self.mutates_workspace == request.mutates_workspace
        )


@dataclass(frozen=True)
class Approval:
    """Immutable approval bound to a request hash and limited scope."""

    approval_id: str
    request_hash: str
    scope: ApprovalScope
    granted_by: int
    granted_at: str
    expires_at: str

    def __post_init__(self) -> None:
        _validate_id(self.approval_id, "approval_id")
        _validate_hash(self.request_hash)
        if not isinstance(self.scope, ApprovalScope):
            raise ValidationError("scope must be an ApprovalScope")
        _validate_int(self.granted_by, "granted_by")
        _validate_timestamp(self.granted_at, "granted_at")
        _validate_timestamp(self.expires_at, "expires_at")
        if parse_utc_timestamp(self.expires_at, "expires_at") <= parse_utc_timestamp(
            self.granted_at, "granted_at"
        ):
            raise ValidationError("expires_at must be later than granted_at")

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "request_hash": self.request_hash,
            "scope": self.scope.to_dict(),
            "granted_by": self.granted_by,
            "granted_at": self.granted_at,
            "expires_at": self.expires_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Approval":
        mapping = _require_mapping(data, "Approval")
        fields = {
            "approval_id",
            "request_hash",
            "scope",
            "granted_by",
            "granted_at",
            "expires_at",
        }
        _require_exact_fields(mapping, name="Approval", required=fields)
        scope_data = _require_mapping(mapping["scope"], "scope")
        scope = ApprovalScope.from_dict(scope_data)
        return cls(
            approval_id=mapping["approval_id"],
            request_hash=mapping["request_hash"],
            scope=scope,
            granted_by=mapping["granted_by"],
            granted_at=mapping["granted_at"],
            expires_at=mapping["expires_at"],
        )

    def is_expired(self, now: datetime) -> bool:
        now_utc = _normalize_now(now)
        return now_utc >= parse_utc_timestamp(self.expires_at, "expires_at")


@dataclass(frozen=True)
class ExecutionRequest:
    """Canonical request binding task, scope, idempotency key and content hash."""

    request_id: str
    idempotency_key: str
    task_id: str
    chat_id: int
    user_id: int
    project_dir: str
    operation: str
    mutates_workspace: bool
    instruction: str
    timeout_seconds: int = 300
    request_hash: str = ""

    def __post_init__(self) -> None:
        _validate_id(self.request_id, "request_id")
        _validate_id(self.idempotency_key, "idempotency_key")
        _validate_id(self.task_id, "task_id")
        _validate_int(self.chat_id, "chat_id")
        _validate_int(self.user_id, "user_id")
        _validate_project_dir(self.project_dir)
        _validate_operation(self.operation)
        _validate_bool(self.mutates_workspace, "mutates_workspace")
        _validate_str(self.instruction, "instruction")
        timeout = _validate_int(self.timeout_seconds, "timeout_seconds")
        if timeout < 1 or timeout > MAX_TIMEOUT_SECONDS:
            raise ValidationError(
                f"timeout_seconds must be between 1 and {MAX_TIMEOUT_SECONDS}"
            )
        expected = self.compute_request_hash()
        if self.request_hash:
            supplied = _validate_hash(self.request_hash)
            if supplied != expected:
                raise ValidationError("request_hash does not match canonical request content")
        else:
            object.__setattr__(self, "request_hash", expected)

    def _hash_payload(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "idempotency_key": self.idempotency_key,
            "task_id": self.task_id,
            "chat_id": self.chat_id,
            "user_id": self.user_id,
            "project_dir": self.project_dir,
            "operation": self.operation,
            "mutates_workspace": self.mutates_workspace,
            "instruction": self.instruction,
            "timeout_seconds": self.timeout_seconds,
        }

    def compute_request_hash(self) -> str:
        return _sha256_canonical(self._hash_payload())

    def to_dict(self) -> dict[str, Any]:
        payload = self._hash_payload()
        payload["request_hash"] = self.request_hash
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ExecutionRequest":
        mapping = _require_mapping(data, "ExecutionRequest")
        fields = {
            "request_id",
            "idempotency_key",
            "task_id",
            "chat_id",
            "user_id",
            "project_dir",
            "operation",
            "mutates_workspace",
            "instruction",
            "timeout_seconds",
            "request_hash",
        }
        _require_exact_fields(mapping, name="ExecutionRequest", required=fields)
        return cls(**{key: mapping[key] for key in fields})

    def is_mutation(self) -> bool:
        return self.mutates_workspace or self.operation in MUTATION_OPERATIONS


@dataclass(frozen=True)
class Evidence:
    """Durable, bounded evidence for an execution or safe recovery outcome."""

    request_id: str
    request_hash: str
    status: str
    summary: str
    output: str | None = None
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    replayed: bool = False

    def __post_init__(self) -> None:
        _validate_id(self.request_id, "request_id")
        _validate_hash(self.request_hash)
        status = _validate_str(self.status, "status", max_length=32)
        if status not in EVIDENCE_STATUSES:
            raise ValidationError(f"status must be one of: {', '.join(sorted(EVIDENCE_STATUSES))}")
        _validate_str(self.summary, "summary", max_length=2000)
        if self.output is not None:
            _validate_str(self.output, "output", max_length=200_000, allow_empty=True)
        if self.error is not None:
            _validate_str(self.error, "error", max_length=4000, allow_empty=True)
        if self.started_at is not None:
            _validate_timestamp(self.started_at, "started_at")
        if self.finished_at is not None:
            _validate_timestamp(self.finished_at, "finished_at")
        if self.started_at is not None and self.finished_at is not None:
            if parse_utc_timestamp(self.finished_at, "finished_at") < parse_utc_timestamp(
                self.started_at, "started_at"
            ):
                raise ValidationError("finished_at must not be earlier than started_at")
        if not isinstance(self.metadata, dict):
            raise ValidationError("metadata must be an object")
        for key in self.metadata:
            if type(key) is not str or not key:
                raise ValidationError("metadata keys must be non-empty strings")
        try:
            canonical_json(self.metadata)
        except (TypeError, ValueError) as exc:
            raise ValidationError("metadata must contain only JSON-compatible values") from exc
        _validate_bool(self.replayed, "replayed")

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "request_hash": self.request_hash,
            "status": self.status,
            "summary": self.summary,
            "output": self.output,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "metadata": copy.deepcopy(self.metadata),
            "replayed": self.replayed,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Evidence":
        mapping = _require_mapping(data, "Evidence")
        fields = {
            "request_id",
            "request_hash",
            "status",
            "summary",
            "output",
            "error",
            "started_at",
            "finished_at",
            "metadata",
            "replayed",
        }
        _require_exact_fields(mapping, name="Evidence", required=fields)
        metadata = _require_mapping(mapping["metadata"], "metadata")
        return cls(
            request_id=mapping["request_id"],
            request_hash=mapping["request_hash"],
            status=mapping["status"],
            summary=mapping["summary"],
            output=mapping["output"],
            error=mapping["error"],
            started_at=mapping["started_at"],
            finished_at=mapping["finished_at"],
            metadata=dict(metadata),
            replayed=mapping["replayed"],
        )


def _normalize_now(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise ValidationError("now must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError("now must be timezone-aware")
    return value.astimezone(timezone.utc)
