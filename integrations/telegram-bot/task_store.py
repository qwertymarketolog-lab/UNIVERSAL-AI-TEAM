"""Durable SQLite task history for the UNIVERSAL-AI-TEAM Telegram bot."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class TaskStoreConflict(Exception):
    """Raised when a request id or idempotency key is reused inconsistently."""


class TaskStore:
    """Small local task journal. Stores task text and model replies, never credentials."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        parent_existed = self.path.parent.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not parent_existed:
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass
        self._initialize()

    @contextmanager
    def _connect(self):
        previous_umask = os.umask(0o077)
        try:
            conn = sqlite3.connect(self.path, timeout=10)
        finally:
            os.umask(previous_umask)
        conn.row_factory = sqlite3.Row
        try:
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    project_dir TEXT NOT NULL,
                    session_id TEXT,
                    status TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    response TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_chat_created "
                "ON tasks(chat_id, created_at DESC)"
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_contracts (
                    task_id TEXT PRIMARY KEY,
                    chat_id INTEGER NOT NULL,
                    contract_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_approvals (
                    approval_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    chat_id INTEGER NOT NULL,
                    request_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    approval_json TEXT NOT NULL,
                    consumed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_approvals_task_chat "
                "ON task_approvals(task_id, chat_id)"
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_execution_requests (
                    request_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    task_id TEXT NOT NULL,
                    chat_id INTEGER NOT NULL,
                    request_hash TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    evidence_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_executions_task_chat "
                "ON task_execution_requests(task_id, chat_id)"
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_evidence (
                    evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    chat_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_evidence_task_chat "
                "ON task_evidence(task_id, chat_id, evidence_id)"
            )

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create(self, chat_id: int, user_id: int, project_dir: str, prompt: str,
               *, status: str = "QUEUED") -> str:
        task_id = "uat-" + uuid.uuid4().hex[:12]
        now = self._now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO tasks
                (task_id, chat_id, user_id, project_dir, status, prompt, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (task_id, chat_id, user_id, project_dir, status, prompt, now, now),
            )
        return task_id

    def update(self, task_id: str, *, status: str, session_id: str | None = None,
               response: str | None = None, error: str | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                """UPDATE tasks SET status = ?, session_id = COALESCE(?, session_id),
                response = COALESCE(?, response), error = ?, updated_at = ?
                WHERE task_id = ?""",
                (status, session_id, response, error, self._now(), task_id),
            )

    def get(self, task_id: str, chat_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE task_id = ? AND chat_id = ?",
                (task_id, chat_id),
            ).fetchone()
        return dict(row) if row else None

    def list_for_chat(self, chat_id: int, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT task_id, status, project_dir, session_id, created_at, updated_at "
                "FROM tasks WHERE chat_id = ? ORDER BY created_at DESC LIMIT ?",
                (chat_id, max(1, min(limit, 50))),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_worker_heartbeats(self) -> list[dict[str, Any]]:
        """Return safe worker status metadata; never exposes environment or credentials."""
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_heartbeats'"
            ).fetchone()
            if exists is None:
                return []
            rows = conn.execute(
                "SELECT worker_id,status,current_task_id,last_heartbeat "
                "FROM worker_heartbeats ORDER BY last_heartbeat DESC LIMIT 20"
            ).fetchall()
        return [dict(row) for row in rows]

    def set_task_contract(self, task_id: str, chat_id: int, contract_json: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO task_contracts
                (task_id, chat_id, contract_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    chat_id = excluded.chat_id,
                    contract_json = excluded.contract_json,
                    updated_at = excluded.updated_at""",
                (task_id, chat_id, contract_json, self._now()),
            )

    def get_task_contract(self, task_id: str, chat_id: int) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT contract_json FROM task_contracts WHERE task_id = ? AND chat_id = ?",
                (task_id, chat_id),
            ).fetchone()
        return row["contract_json"] if row else None

    def save_approval(self, approval_id: str, task_id: str, chat_id: int,
                      request_hash: str, status: str, expires_at: str,
                      approval_json: str, *, created_at: str | None = None) -> None:
        now = created_at or self._now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO task_approvals
                (approval_id, task_id, chat_id, request_hash, status, expires_at,
                 approval_json, consumed_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
                (approval_id, task_id, chat_id, request_hash, status, expires_at,
                 approval_json, now, now),
            )

    def get_approval(self, approval_id: str, *,
                     chat_id: int | None = None, task_id: str | None = None
                     ) -> dict[str, Any] | None:
        query = "SELECT * FROM task_approvals WHERE approval_id = ?"
        params: list[Any] = [approval_id]
        if chat_id is not None:
            query += " AND chat_id = ?"
            params.append(chat_id)
        if task_id is not None:
            query += " AND task_id = ?"
            params.append(task_id)
        with self._connect() as conn:
            row = conn.execute(query, params).fetchone()
        return dict(row) if row else None

    def register_execution_request(self, request_id: str, idempotency_key: str,
                                   task_id: str, chat_id: int, request_hash: str,
                                   request_json: str, *,
                                   created_at: str | None = None) -> dict[str, Any]:
        now = created_at or self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            by_id = conn.execute(
                "SELECT * FROM task_execution_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            by_key = conn.execute(
                "SELECT * FROM task_execution_requests WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if by_id is not None or by_key is not None:
                if by_id is None or by_key is None:
                    raise TaskStoreConflict(
                        "request_id or idempotency_key is already registered"
                    )
                if not (
                    by_id["request_id"] == by_key["request_id"] == request_id
                    and by_id["idempotency_key"] == idempotency_key
                    and by_id["request_hash"] == request_hash
                    and by_id["task_id"] == task_id
                    and by_id["chat_id"] == chat_id
                ):
                    raise TaskStoreConflict(
                        "request_id or idempotency_key was reused with different content"
                    )
                return dict(by_id)
            conn.execute(
                """INSERT INTO task_execution_requests
                (request_id, idempotency_key, task_id, chat_id, request_hash,
                 request_json, status, evidence_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'CREATED', NULL, ?, ?)""",
                (request_id, idempotency_key, task_id, chat_id, request_hash,
                 request_json, now, now),
            )
            row = conn.execute(
                "SELECT * FROM task_execution_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            return dict(row)

    def get_execution(self, request_id: str, chat_id: int | None = None
                      ) -> dict[str, Any] | None:
        query = "SELECT * FROM task_execution_requests WHERE request_id = ?"
        params: list[Any] = [request_id]
        if chat_id is not None:
            query += " AND chat_id = ?"
            params.append(chat_id)
        with self._connect() as conn:
            row = conn.execute(query, params).fetchone()
        return dict(row) if row else None

    def consume_approval_and_claim(
        self, request_id: str, idempotency_key: str, request_hash: str,
        approval_id: str, task_id: str, chat_id: int, now_iso: str,
    ) -> tuple[str, dict[str, Any] | None]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM task_execution_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            key_row = conn.execute(
                "SELECT * FROM task_execution_requests WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if row is None or key_row is None:
                raise TaskStoreConflict("execution request is not registered")
            if row["request_id"] != key_row["request_id"] or row["request_id"] != request_id:
                raise TaskStoreConflict("request_id and idempotency_key do not identify one request")
            if (row["idempotency_key"] != idempotency_key
                    or row["request_hash"] != request_hash
                    or row["task_id"] != task_id
                    or row["chat_id"] != chat_id):
                raise TaskStoreConflict("idempotency key was reused with a different request")
            if row["status"] != "CREATED":
                return row["status"], dict(row)
            approval = conn.execute(
                """SELECT * FROM task_approvals
                WHERE approval_id = ? AND task_id = ? AND chat_id = ?""",
                (approval_id, task_id, chat_id),
            ).fetchone()
            if approval is None:
                return "DENIED", None
            if approval["status"] != "ACTIVE":
                return "DENIED", None
            if approval["request_hash"] != request_hash:
                return "DENIED", None
            cursor = conn.execute(
                """UPDATE task_approvals
                SET status = 'CONSUMED', consumed_at = ?, updated_at = ?
                WHERE approval_id = ? AND request_hash = ? AND task_id = ? AND chat_id = ?
                  AND status = 'ACTIVE' AND expires_at > ?""",
                (now_iso, now_iso, approval_id, request_hash, task_id, chat_id, now_iso),
            )
            if cursor.rowcount != 1:
                return "DENIED", None
            claim = conn.execute(
                """UPDATE task_execution_requests
                SET status = 'STARTED', updated_at = ?
                WHERE request_id = ? AND status = 'CREATED'""",
                (now_iso, request_id),
            )
            if claim.rowcount != 1:
                raise TaskStoreConflict("execution request could not be claimed atomically")
            claimed = conn.execute(
                "SELECT * FROM task_execution_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            return "CLAIMED", dict(claimed)

    def finalize_execution(
        self, request_id: str, task_id: str, chat_id: int, status: str,
        evidence_json: str, task_status: str, task_response: str | None,
        task_error: str | None, now_iso: str,
    ) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                """UPDATE task_execution_requests
                SET status = ?, evidence_json = ?, updated_at = ?
                WHERE request_id = ? AND task_id = ? AND chat_id = ? AND status = 'STARTED'""",
                (status, evidence_json, now_iso, request_id, task_id, chat_id),
            )
            if cursor.rowcount != 1:
                return False
            self._write_evidence_row(
                conn,
                request_id=request_id,
                task_id=task_id,
                chat_id=chat_id,
                status=status,
                evidence_json=evidence_json,
                created_at=now_iso,
            )
            task_cursor = conn.execute(
                """UPDATE tasks SET status = ?, response = ?, error = ?, updated_at = ?
                WHERE task_id = ? AND chat_id = ?""",
                (task_status, task_response, task_error, now_iso, task_id, chat_id),
            )
            if task_cursor.rowcount != 1:
                raise TaskStoreConflict("task row was not found for finalization")
            return True

    def list_executions_for_task(self, task_id: str, chat_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_execution_requests "
                "WHERE task_id = ? AND chat_id = ? ORDER BY created_at ASC",
                (task_id, chat_id),
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _write_evidence_row(
        conn: sqlite3.Connection, *, request_id: str, task_id: str,
        chat_id: int, status: str, evidence_json: str, created_at: str,
    ) -> None:
        conn.execute(
            """INSERT INTO task_evidence
            (request_id, task_id, chat_id, status, evidence_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (request_id, task_id, chat_id, status, evidence_json, created_at),
        )

    def revoke_active_approvals(self, task_id: str, chat_id: int,
                                now_iso: str) -> list[str]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """SELECT approval_id FROM task_approvals
                WHERE task_id = ? AND chat_id = ? AND status = 'ACTIVE'""",
                (task_id, chat_id),
            ).fetchall()
            approval_ids = [row["approval_id"] for row in rows]
            if approval_ids:
                conn.execute(
                    """UPDATE task_approvals
                    SET status = 'REVOKED', updated_at = ?
                    WHERE task_id = ? AND chat_id = ? AND status = 'ACTIVE'""",
                    (now_iso, task_id, chat_id),
                )
            return approval_ids

    def list_evidence(self, task_id: str, chat_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_evidence WHERE task_id = ? AND chat_id = ? "
                "ORDER BY evidence_id ASC",
                (task_id, chat_id),
            ).fetchall()
        return [dict(row) for row in rows]
