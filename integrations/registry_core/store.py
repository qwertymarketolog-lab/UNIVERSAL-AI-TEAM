"""SQLite persistence for integration records and append-only operation history."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .models import IntegrationRecord, OperationResult, utc_now


class RegistryStore:
    def __init__(self, database: str | Path = ":memory:") -> None:
        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.database, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute("""CREATE TABLE IF NOT EXISTS integrations (
                id TEXT PRIMARY KEY,
                record_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            self._db.execute("""CREATE TABLE IF NOT EXISTS operations (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                operation_id TEXT NOT NULL UNIQUE,
                integration_id TEXT,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                result_json TEXT NOT NULL,
                FOREIGN KEY(integration_id) REFERENCES integrations(id)
            )""")
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def upsert(self, record: IntegrationRecord) -> None:
        payload = json.dumps(record.to_dict(), sort_keys=True)
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO integrations(id, record_json, updated_at) VALUES(?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET record_json=excluded.record_json, updated_at=excluded.updated_at",
                (record.id, payload, utc_now()),
            )

    def get(self, integration_id: str) -> IntegrationRecord | None:
        with self._lock:
            row = self._db.execute("SELECT record_json FROM integrations WHERE id = ?", (integration_id,)).fetchone()
        return IntegrationRecord.from_dict(json.loads(row["record_json"])) if row else None

    def list(self) -> tuple[IntegrationRecord, ...]:
        with self._lock:
            rows = self._db.execute("SELECT record_json FROM integrations ORDER BY id").fetchall()
        return tuple(IntegrationRecord.from_dict(json.loads(row["record_json"])) for row in rows)

    def record_operation(self, integration_id: str | None, action: str, actor: str, result: OperationResult) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO operations(operation_id, integration_id, action, actor, result_json) VALUES(?, ?, ?, ?, ?)",
                (result.operation_id, integration_id, action, actor, json.dumps(result.to_dict(), sort_keys=True)),
            )

    def list_operations(self, integration_id: str | None = None) -> tuple[dict[str, Any], ...]:
        query = "SELECT operation_id, integration_id, action, actor, result_json FROM operations"
        params: tuple[Any, ...] = ()
        if integration_id is not None:
            query += " WHERE integration_id = ?"
            params = (integration_id,)
        query += " ORDER BY sequence"
        with self._lock:
            rows = self._db.execute(query, params).fetchall()
        return tuple({
            "operation_id": row["operation_id"],
            "integration_id": row["integration_id"],
            "action": row["action"],
            "actor": row["actor"],
            "result": json.loads(row["result_json"]),
        } for row in rows)
