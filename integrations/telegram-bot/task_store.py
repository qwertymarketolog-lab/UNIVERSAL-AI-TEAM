"""Durable SQLite task history for the UNIVERSAL-AI-TEAM Telegram bot."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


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

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create(self, chat_id: int, user_id: int, project_dir: str, prompt: str) -> str:
        task_id = "uat-" + uuid.uuid4().hex[:12]
        now = self._now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO tasks
                (task_id, chat_id, user_id, project_dir, status, prompt, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'QUEUED', ?, ?, ?)""",
                (task_id, chat_id, user_id, project_dir, prompt, now, now),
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
