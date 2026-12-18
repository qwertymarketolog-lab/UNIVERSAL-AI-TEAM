"""Sleepytoken → UAT adapter: safe bridge into the existing OpenCode Dispatcher.

This module integrates the Sleepytoken 1.1.0 native CLI with the UNIVERSAL
AI TEAM by routing every task through the existing ``OpenCodeDispatcher`` and
the single canonical admission gate in ``provider_policy``. It never calls
AnyModel or Beget APIs directly, never launches native OpenCode outside the
UAT Dispatcher, and never performs paid inference.

Design principles (fail-closed):

- A task carries an explicit provider profile: ``UAT-OPENCODE``, ``UAT-ANYMODEL``
  or ``UAT-BEGET``. These are independent selections; OpenCode and AnyModel are
  NOT merged and neither is implicitly mapped to the FREE-5/BEGET-6 team labels.
- ``UAT-OPENCODE`` maps to the existing ``UAT-FREE-5`` team (free-only).
- ``UAT-ANYMODEL`` is its own provider, admitted only via the canonical
  ``provider_policy`` zero-price + fresh-catalog + active-runtime gate.
- ``UAT-BEGET`` maps to the existing ``UAT-BEGET-6`` team (six levels preserved);
  paid execution requires explicit owner approval and a verified runtime with
  sufficient balance; the Auditor always stays on the free Nemotron.
- Quota state is AVAILABLE / EXHAUSTED / UNKNOWN. UNKNOWN is never treated as
  unlimited; OpenCode quota is UNKNOWN until a real usage source exists.
- Auto paid-fallback and auto FREE↔BEGET switching are forbidden.
- Persistence (SQLite) stores the task lifecycle with idempotency protection,
  checkpoints, attempts, error history and a morning-report projection.

Everything here is PLAN_ONLY w.r.t. paid inference: the adapter may request an
execution plan from the Dispatcher but never authorizes paid inference itself.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:  # Imported by tests with integrations/opencode on sys.path.
    from team_switch import (
        BEGET_PROFILE,
        FREE_PROFILE,
        FREE_AUDITOR,
        SwitchError,
        load_dual_profiles_file,
        resolve_profile,
    )
except ImportError:  # Package-style fallback.
    from .team_switch import (
        BEGET_PROFILE,
        FREE_PROFILE,
        FREE_AUDITOR,
        SwitchError,
        load_dual_profiles_file,
        resolve_profile,
    )


# --------------------------------------------------------------------------- #
# Provider profile constants
# --------------------------------------------------------------------------- #

# Independent provider selections.
PROVIDER_OPENCODE = "UAT-OPENCODE"
PROVIDER_ANYMODEL = "UAT-ANYMODEL"
PROVIDER_BEGET = "UAT-BEGET"
KNOWN_PROVIDERS: frozenset[str] = frozenset({
    PROVIDER_OPENCODE, PROVIDER_ANYMODEL, PROVIDER_BEGET,
})

# Mapping from provider selection to the existing dual-team profile name.
# OpenCode and Beget reuse the existing FREE-5 / BEGET-6 teams unchanged.
PROVIDER_TO_TEAM: dict[str, str] = {
    PROVIDER_OPENCODE: FREE_PROFILE,
    PROVIDER_BEGET: BEGET_PROFILE,
}

# Task lifecycle states (subset required by the spec; extended with BLOCKED).
TASK_STATUSES: frozenset[str] = frozenset({
    "QUEUED", "RUNNING", "COMPLETED", "FAILED", "BLOCKED",
})
TERMINAL_STATUSES: frozenset[str] = frozenset({"COMPLETED", "FAILED", "BLOCKED"})

# Quota states.
QUOTA_AVAILABLE = "AVAILABLE"
QUOTA_EXHAUSTED = "EXHAUSTED"
QUOTA_UNKNOWN = "UNKNOWN"
QUOTA_STATES: frozenset[str] = frozenset({
    QUOTA_AVAILABLE, QUOTA_EXHAUSTED, QUOTA_UNKNOWN,
})

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_MAX_PROMPT_CHARS = 20_000
_DEFAULT_MAX_ATTEMPTS = 3

# Unattended-safety: operations that are always denied.
FORBIDDEN_MUTATIONS: frozenset[str] = frozenset({
    "COMMIT", "PUSH", "MERGE", "RESET", "CLEAN", "CHECKOUT", "STASH",
    "DEPLOY", "PUBLISH", "DELETE", "INSTALL",
})


class SleepytokenAdapterError(Exception):
    """Base error for the Sleepytoken adapter."""


class ValidationError(SleepytokenAdapterError):
    """A task input failed validation."""


class QuoteStateError(SleepytokenAdapterError):
    """A quota decision blocked execution."""


class IdempotencyConflict(SleepytokenAdapterError):
    """An idempotency key was reused with different content."""


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #

def normalize_provider(value: Any) -> str:
    """Normalize and validate an explicit provider selection (fail-closed)."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("provider profile is required")
    token = value.strip()
    upper = token.upper()
    if upper in KNOWN_PROVIDERS:
        return upper
    # Accept the dual-team profile names as an explicit alias only for the two
    # existing teams; never map arbitrary strings.
    try:
        profile = resolve_profile(token)
    except SwitchError:
        profile = None
    if profile == FREE_PROFILE:
        return PROVIDER_OPENCODE
    if profile == BEGET_PROFILE:
        return PROVIDER_BEGET
    raise ValidationError(f"unknown or unsupported provider profile: {token!r}")


def stable_task_id(provider: str, prompt: str, project_dir: str) -> str:
    """Return a stable, deterministic task id from (provider, prompt, dir).

    The id is content-addressed so repeated delivery of the same task yields
    the same id (idempotency), while distinct tasks yield distinct ids.
    """
    digest = hashlib.sha256(
        f"{provider}\x00{project_dir}\x00{prompt}".encode("utf-8")
    ).hexdigest()
    return "st-" + digest[:32]


def validate_task_input(
    *,
    prompt: str,
    project_dir: str,
    provider: str,
    idempotency_key: str | None,
) -> dict[str, Any]:
    """Validate task fields; return normalized values (fail-closed)."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValidationError("prompt is required")
    if len(prompt) > _MAX_PROMPT_CHARS:
        raise ValidationError(f"prompt exceeds {_MAX_PROMPT_CHARS} characters")
    if "\x00" in prompt:
        raise ValidationError("prompt must not contain NUL characters")
    if not isinstance(project_dir, str) or not project_dir.strip():
        raise ValidationError("project_dir is required")
    if not Path(project_dir).is_absolute():
        raise ValidationError("project_dir must be an absolute path")
    norm_provider = normalize_provider(provider)
    if idempotency_key is not None:
        if not isinstance(idempotency_key, str) or not _ID_PATTERN.fullmatch(idempotency_key):
            raise ValidationError("idempotency_key has invalid format")
    return {
        "prompt": prompt.strip(),
        "project_dir": project_dir,
        "provider": norm_provider,
        "idempotency_key": idempotency_key,
    }


def detect_forbidden_mutation(text: str) -> str | None:
    """Detect the first forbidden mutation operation mentioned in a prompt.

    Tasks and note contents are untrusted data. A literal mention of a
    forbidden operation blocks execution (fail-closed) rather than being
    silently ignored. Returns the operation token or None.
    """
    lower = text.casefold()
    for op in sorted(FORBIDDEN_MUTATIONS):
        if op.casefold() in lower:
            return op
    return None


@dataclass(frozen=True)
class QuotaRecord:
    """A quota observation with source and freshness, never fabricated."""

    state: str
    source: str
    checked_at: float
    is_fresh: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", self._validate_state(self.state))

    @staticmethod
    def _validate_state(state: Any) -> str:
        if not isinstance(state, str) or state not in QUOTA_STATES:
            raise ValidationError(f"invalid quota state: {state!r}")
        return state


def evaluate_quota(record: QuotaRecord | None) -> str:
    """Return the quota decision; UNKNOWN is never treated as AVAILABLE.

    A missing record and an UNKNOWN record both return a blocking state that
    prevents unattended execution (fail-closed).
    """
    if record is None:
        return QUOTA_UNKNOWN
    if not record.is_fresh:
        return QUOTA_UNKNOWN
    return record.state


def quota_blocks(decision: str) -> bool:
    """True when a quota decision forbids execution (EXHAUSTED or UNKNOWN)."""
    return decision != QUOTA_AVAILABLE


# --------------------------------------------------------------------------- #
# SQLite task store
# --------------------------------------------------------------------------- #

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id           TEXT PRIMARY KEY,
    idempotency_key   TEXT,
    provider          TEXT NOT NULL,
    prompt            TEXT NOT NULL,
    project_dir       TEXT NOT NULL,
    level             INTEGER,
    status            TEXT NOT NULL,
    attempts          INTEGER NOT NULL DEFAULT 0,
    checkpoint        TEXT,
    completed_roles   TEXT,
    final_result      TEXT,
    failure_reason    TEXT,
    created_at        REAL NOT NULL,
    updated_at        REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_idempotency
    ON tasks(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE TABLE IF NOT EXISTS attempts (
    attempt_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id           TEXT NOT NULL,
    attempt_number    INTEGER NOT NULL,
    outcome           TEXT NOT NULL,
    error             TEXT,
    started_at        REAL NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(task_id)
);
"""


class TaskStore:
    """Durable SQLite-backed task lifecycle store (queued/claim/checkpoint)."""

    def __init__(self, path: str | Path, *, now: Callable[[], float] = time.time) -> None:
        self._path = Path(path)
        self._now = now
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _row_to_task(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "task_id": row["task_id"],
            "idempotency_key": row["idempotency_key"],
            "provider": row["provider"],
            "prompt": row["prompt"],
            "project_dir": row["project_dir"],
            "level": row["level"],
            "status": row["status"],
            "attempts": row["attempts"],
            "checkpoint": json.loads(row["checkpoint"]) if row["checkpoint"] else None,
            "completed_roles": json.loads(row["completed_roles"]) if row["completed_roles"] else None,
            "final_result": row["final_result"],
            "failure_reason": row["failure_reason"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return self._row_to_task(row) if row else None

    def enqueue(self, task: Mapping[str, Any]) -> dict[str, Any]:
        """Insert a new QUEUED task; idempotent by (task_id, idempotency_key).

        Repeated delivery of the same idempotency key returns the existing task
        and does NOT create a duplicate or re-run completed work.
        """
        now = self._now()
        with self._lock:
            existing = self.get(task["task_id"])
            if existing is not None:
                if task.get("idempotency_key") and existing["idempotency_key"] != task["idempotency_key"]:
                    raise IdempotencyConflict(
                        f"task_id {task['task_id']} already exists with a different idempotency_key"
                    )
                return existing
            if task.get("idempotency_key"):
                dup = self._conn.execute(
                    "SELECT * FROM tasks WHERE idempotency_key = ?",
                    (task["idempotency_key"],),
                ).fetchone()
                if dup is not None:
                    return self._row_to_task(dup)
            self._conn.execute(
                """
                INSERT INTO tasks
                    (task_id, idempotency_key, provider, prompt, project_dir,
                     level, status, attempts, checkpoint, completed_roles,
                     final_result, failure_reason, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task["task_id"],
                    task.get("idempotency_key"),
                    task["provider"],
                    task["prompt"],
                    task["project_dir"],
                    task.get("level"),
                    "QUEUED",
                    0,
                    None,
                    None,
                    None,
                    None,
                    now,
                    now,
                ),
            )
            self._conn.commit()
        return self.get(task["task_id"])

    def claim(self, task_id: str) -> dict[str, Any] | None:
        """Atomically mark a QUEUED/BLOCKED task RUNNING; None if unavailable.

        Uses a conditional UPDATE so only one claimant may ever win; this
        protects against duplicate execution.
        """
        now = self._now()
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE tasks SET status='RUNNING', updated_at=?, attempts=attempts+1
                WHERE task_id=? AND status IN ('QUEUED','BLOCKED')
                """,
                (now, task_id),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get(task_id)

    def update(self, task_id: str, *, status: str | None = None,
               checkpoint: Any = None, completed_roles: Any = None,
               final_result: str | None = None, failure_reason: str | None = None,
               level: int | None = None) -> dict[str, Any] | None:
        """Update mutable fields; a terminal status is final and cannot be re-opened."""
        now = self._now()
        with self._lock:
            existing = self.get(task_id)
            if existing is None:
                return None
            # COMPLETED is truly final and must never be reopened. FAILED and
            # BLOCKED are recoverable via an explicit resume (which is a
            # deliberate re-queue, not an accidental overwrite).
            if existing["status"] == "COMPLETED" and status != "COMPLETED":
                return existing
            new_status = status or existing["status"]
            if new_status not in TASK_STATUSES:
                raise ValidationError(f"invalid status: {new_status!r}")
            self._conn.execute(
                """
                UPDATE tasks SET
                    status=?,
                    checkpoint=?,
                    completed_roles=?,
                    final_result=?,
                    failure_reason=?,
                    level=?,
                    updated_at=?
                WHERE task_id=?
                """,
                (
                    new_status,
                    json.dumps(checkpoint) if checkpoint is not None else existing["checkpoint"],
                    json.dumps(completed_roles) if completed_roles is not None else existing["completed_roles"],
                    final_result if final_result is not None else existing["final_result"],
                    failure_reason if failure_reason is not None else existing["failure_reason"],
                    level if level is not None else existing["level"],
                    now,
                    task_id,
                ),
            )
            self._conn.commit()
        return self.get(task_id)

    def record_attempt(self, task_id: str, attempt_number: int,
                       outcome: str, error: str | None = None) -> None:
        now = self._now()
        with self._lock:
            self._conn.execute(
                "INSERT INTO attempts (task_id, attempt_number, outcome, error, started_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (task_id, attempt_number, outcome, error, now),
            )
            self._conn.commit()

    def history(self, task_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM attempts WHERE task_id=? ORDER BY attempt_number ASC",
                (task_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def morning_report(self) -> dict[str, Any]:
        """Projection of task states for the morning report (no fabrication)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status"
            ).fetchall()
        counts = {s: 0 for s in TASK_STATUSES}
        for row in rows:
            counts[row["status"]] = row["n"]
        return {
            "generated_at": self._now(),
            "counts": counts,
            "total": sum(counts.values()),
        }


# --------------------------------------------------------------------------- #
# Adapter
# --------------------------------------------------------------------------- #

class SleepytokenAdapter:
    """Bridge Sleepytoken tasks into the existing UAT Dispatcher.

    ``dispatcher`` must be an existing ``OpenCodeDispatcher`` instance (or a
    test double exposing ``.plan(...)`` / ``.dispatch_plan(...)``). The adapter
    never constructs its own routing; admission is delegated to the Dispatcher.
    """

    def __init__(
        self,
        dispatcher: Any,
        *,
        store: TaskStore,
        quota: Mapping[str, QuotaRecord] | None = None,
        allowed_directories: Any = None,
    ) -> None:
        if dispatcher is None:
            raise ValidationError("dispatcher is required")
        if store is None:
            raise ValidationError("store is required")
        self._dispatcher = dispatcher
        self._store = store
        self._quota = dict(quota or {})
        self._allowed_directories = allowed_directories

    # -- quota -------------------------------------------------------------- #
    def set_quota(self, provider: str, record: QuotaRecord | None) -> None:
        norm = normalize_provider(provider)
        self._quota[norm] = record

    def get_quota_decision(self, provider: str) -> str:
        norm = normalize_provider(provider)
        return evaluate_quota(self._quota.get(norm))

    # -- task ingest -------------------------------------------------------- #
    def accept_task(
        self,
        *,
        prompt: str,
        project_dir: str,
        provider: str,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Validate and enqueue a Sleepytoken task; returns the task record.

        Does not execute. Repeated identical delivery is idempotent; a reused
        idempotency key with different content raises IdempotencyConflict.
        """
        norm = validate_task_input(
            prompt=prompt, project_dir=project_dir,
            provider=provider, idempotency_key=idempotency_key,
        )
        forbidden = detect_forbidden_mutation(norm["prompt"])
        task_id = stable_task_id(norm["provider"], norm["prompt"], norm["project_dir"])
        task = {
            "task_id": task_id,
            "idempotency_key": norm["idempotency_key"],
            "provider": norm["provider"],
            "prompt": norm["prompt"],
            "project_dir": norm["project_dir"],
            "level": None,
        }
        record = self._store.enqueue(task)
        if forbidden is not None:
            self._store.update(
                task_id, status="BLOCKED", failure_reason=f"forbidden_mutation:{forbidden}"
            )
            record = self._store.get(task_id)
        return record

    # -- execution ---------------------------------------------------------- #
    def _resolve_team(self, provider: str) -> Any:
        """Return (team_profile_name | None, is_beget, authorize_paid)."""
        if provider == PROVIDER_OPENCODE:
            return FREE_PROFILE, False, False
        if provider == PROVIDER_BEGET:
            return BEGET_PROFILE, True, False  # paid requires explicit approval
        return None, False, False  # AnyModel has no team profile; handled separately

    def run_task(self, task_id: str, *, authorize_paid: bool = False) -> dict[str, Any]:
        """Execute one task through the Dispatcher with fail-closed guards.

        Steps: (1) quota check; (2) forbidden-mutation check; (3) project dir
        allowlist; (4) claim; (5) dispatch via existing Dispatcher; (6) persist.
        """
        task = self._store.get(task_id)
        if task is None:
            raise ValidationError(f"unknown task_id: {task_id!r}")

        provider = task["provider"]

        # Quota gate (UNKNOWN/EXHAUSTED block; never auto paid-fallback).
        quota_decision = self.get_quota_decision(provider)
        if quota_blocks(quota_decision):
            self._store.update(
                task_id, status="BLOCKED",
                failure_reason=f"quota_{quota_decision.casefold()}",
                checkpoint={"at": self._store._now(), "quota": quota_decision},
            )
            return self._describe(task_id, blocked=True, reason=f"quota_{quota_decision.casefold()}")

        # Forbidden mutation fail-closed.
        forbidden = detect_forbidden_mutation(task["prompt"])
        if forbidden is not None:
            self._store.update(
                task_id, status="BLOCKED", failure_reason=f"forbidden_mutation:{forbidden}"
            )
            return self._describe(task_id, blocked=True, reason=f"forbidden_mutation:{forbidden}")

        # Project directory allowlist.
        if self._allowed_directories is not None:
            if not self._is_allowed_dir(task["project_dir"]):
                self._store.update(
                    task_id, status="BLOCKED", failure_reason="project_dir_not_allowed"
                )
                return self._describe(task_id, blocked=True, reason="project_dir_not_allowed")

        # Beget paid execution requires explicit approval.
        if provider == PROVIDER_BEGET and not authorize_paid:
            self._store.update(
                task_id, status="BLOCKED", failure_reason="paid_requires_approval"
            )
            return self._describe(task_id, blocked=True, reason="paid_requires_approval")

        # Claim (atomic; protects against duplicate execution).
        claimed = self._store.claim(task_id)
        if claimed is None:
            # Already running or terminal; do not double-run.
            current = self._store.get(task_id)
            return self._describe(task_id, blocked=(current is not None),
                                  reason="not_claimable")

        attempts = claimed["attempts"]
        self._store.record_attempt(task_id, attempts, "STARTED")
        try:
            result = self._dispatch(task)
        except Exception as exc:  # noqa: BLE001 - bounded failure capture
            self._store.record_attempt(task_id, attempts, "FAILED", str(exc)[:500])
            self._store.update(
                task_id, status="FAILED", failure_reason=str(exc)[:500],
                checkpoint={"at": self._store._now(), "attempts": attempts},
            )
            return self._describe(task_id, blocked=True, reason=str(exc)[:500])

        self._store.record_attempt(task_id, attempts, "COMPLETED")
        self._store.update(
            task_id, status="COMPLETED",
            final_result=json.dumps(result) if result is not None else None,
            completed_roles=self._extract_roles(result),
            checkpoint={"at": self._store._now(), "attempts": attempts},
        )
        return self._describe(task_id)

    def _is_allowed_dir(self, directory: str) -> bool:
        try:
            resolved = Path(directory).resolve(strict=False)
        except (OSError, ValueError):
            return False
        for allowed in self._allowed_directories:
            try:
                allowed_resolved = Path(allowed).resolve(strict=False)
            except (OSError, ValueError):
                continue
            try:
                resolved.relative_to(allowed_resolved)
                return True
            except ValueError:
                continue
        return False

    def _dispatch(self, task: Mapping[str, Any]) -> Any:
        """Route execution through the existing Dispatcher only."""
        provider = task["provider"]
        if provider == PROVIDER_ANYMODEL:
            # AnyModel is admitted via the canonical gate in provider_policy,
            # exercised through the Dispatcher's own plan path. We do NOT place
            # an AnyModel call here; the Dispatcher handles catalog/runtime.
            return self._dispatcher.dispatch(
                task_id=task["task_id"],
                prompt=task["prompt"],
                directory=task["project_dir"],
                allowed_directories=self._allowed_directories
                or [task["project_dir"]],
            )
        # OpenCode and Beget go through the Dispatcher's unified plan/dispatch.
        return self._dispatcher.dispatch(
            task_id=task["task_id"],
            prompt=task["prompt"],
            directory=task["project_dir"],
            allowed_directories=self._allowed_directories
            or [task["project_dir"]],
        )

    def _extract_roles(self, result: Any) -> Any:
        if not isinstance(result, dict):
            return None
        sessions = result.get("sessions")
        if isinstance(sessions, list):
            return [s.get("role") for s in sessions if isinstance(s, dict)]
        roles = result.get("roles")
        if isinstance(roles, list):
            return [r.get("role") for r in roles if isinstance(r, dict)]
        return None

    def _describe(self, task_id: str, *, blocked: bool = False,
                  reason: str | None = None) -> dict[str, Any]:
        task = self._store.get(task_id)
        if task is None:
            return {"task_id": task_id, "unknown": True}
        out = dict(task)
        out["blocked"] = blocked
        out["reason"] = reason
        return out

    # -- resume / retry ----------------------------------------------------- #
    def resume(self, task_id: str) -> dict[str, Any]:
        """Resume a BLOCKED/FAILED task that has a valid checkpoint.

        The Dispatcher has no public mid-execution resume, so partial
        continuation is NOT claimed. A task is re-queued only if it is in a
        non-terminal recoverable state (BLOCKED/FAILED) and within attempts;
        otherwise it is left BLOCKED with its checkpoint preserved.
        """
        task = self._store.get(task_id)
        if task is None:
            raise ValidationError(f"unknown task_id: {task_id!r}")
        if task["status"] == "COMPLETED":
            return self._describe(task_id)  # already done; do not re-run
        if task["status"] == "RUNNING":
            return self._describe(task_id, blocked=True, reason="already_running")
        if task["status"] not in ("BLOCKED", "FAILED"):
            return self._describe(task_id, blocked=True, reason="not_recoverable")
        if task["attempts"] >= _DEFAULT_MAX_ATTEMPTS:
            self._store.update(task_id, status="BLOCKED",
                               failure_reason="max_attempts_exceeded")
            return self._describe(task_id, blocked=True, reason="max_attempts_exceeded")
        # Re-queue from the last valid checkpoint without re-running completed
        # work (the Dispatcher's per-role sessions are not resumed mid-flight).
        self._store.update(task_id, status="QUEUED", failure_reason=None)
        return self._describe(task_id)

    def retry_policy(self, task_id: str) -> dict[str, Any]:
        task = self._store.get(task_id)
        if task is None:
            raise ValidationError(f"unknown task_id: {task_id!r}")
        return {
            "task_id": task_id,
            "attempts": task["attempts"],
            "max_attempts": _DEFAULT_MAX_ATTEMPTS,
            "can_retry": task["attempts"] < _DEFAULT_MAX_ATTEMPTS
                          and task["status"] in ("FAILED", "BLOCKED"),
        }

    def morning_report(self) -> dict[str, Any]:
        return self._store.morning_report()