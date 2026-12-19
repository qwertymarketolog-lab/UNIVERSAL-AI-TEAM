"""Private, versioned SQLite persistence for the integration registry."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from .models import IntegrationRecord, OperationResult, utc_now

SCHEMA_VERSION = 1
BUSY_TIMEOUT_MS = 5_000


class OperationIdConflictError(ValueError):
    """Raised when an operation ID has already been journaled."""


class RegistryStore:
    def __init__(self, database: str | Path = ":memory:") -> None:
        raw_database = str(database)
        if raw_database == ":memory:":
            self.database = raw_database
        else:
            db_path = Path(raw_database).expanduser()
            db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            flags = os.O_CREAT | os.O_RDWR
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            fd = os.open(db_path, flags, 0o600)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise ValueError("registry database path must be a regular file")
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
            self.database = str(db_path)

        self._lock = threading.RLock()
        self._db = sqlite3.connect(
            self.database,
            timeout=BUSY_TIMEOUT_MS / 1_000,
            check_same_thread=False,
            isolation_level=None,
        )
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            if self.database != ":memory:":
                mode = self._db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
                if str(mode).lower() != "wal":
                    raise RuntimeError(f"SQLite WAL mode unavailable (reported {mode!r})")
                self._db.execute("PRAGMA synchronous = FULL")
            self._initialize_schema()
        except Exception:
            self._db.close()
            raise

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.rollback()
                raise
            else:
                self._db.commit()

    def _initialize_schema(self) -> None:
        with self._transaction():
            version = int(self._db.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION or version < 0:
                raise RuntimeError(
                    f"unsupported registry schema version {version}; "
                    f"this build supports {SCHEMA_VERSION}"
                )
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS integrations (
                    id TEXT PRIMARY KEY,
                    record_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS operations (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    operation_id TEXT NOT NULL UNIQUE,
                    integration_id TEXT,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    FOREIGN KEY(integration_id) REFERENCES integrations(id)
                )"""
            )
            if version == 0:
                self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _assert_record_owner(self, record: IntegrationRecord) -> None:
        row = self._db.execute(
            "SELECT record_json FROM integrations WHERE id = ?", (record.id,)
        ).fetchone()
        if row is None:
            return
        try:
            existing = json.loads(row["record_json"])
            existing_owner = existing["adapter_id"]
        except (TypeError, KeyError, json.JSONDecodeError) as exc:
            raise ValueError(f"stored integration record is invalid: {record.id}") from exc
        if existing_owner != record.adapter_id:
            raise ValueError(
                f"integration {record.id!r} is owned by adapter "
                f"{existing_owner!r}, not {record.adapter_id!r}"
            )

    def _upsert_unlocked(self, record: IntegrationRecord) -> None:
        self._assert_record_owner(record)
        payload = json.dumps(record.to_dict(), sort_keys=True)
        self._db.execute(
            "INSERT INTO integrations(id, record_json, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "record_json=excluded.record_json, updated_at=excluded.updated_at",
            (record.id, payload, utc_now()),
        )

    def _insert_operation_unlocked(
        self, integration_id: str | None, action: str, actor: str, result: OperationResult
    ) -> None:
        exists = self._db.execute(
            "SELECT 1 FROM operations WHERE operation_id = ?", (result.operation_id,)
        ).fetchone()
        if exists is not None:
            raise OperationIdConflictError(
                f"operation_id already recorded: {result.operation_id}"
            )
        self._db.execute(
            "INSERT INTO operations(operation_id, integration_id, action, actor, result_json) "
            "VALUES(?, ?, ?, ?, ?)",
            (
                result.operation_id,
                integration_id,
                action,
                actor,
                json.dumps(result.to_dict(), sort_keys=True),
            ),
        )

    def upsert(self, record: IntegrationRecord) -> None:
        with self._transaction():
            self._upsert_unlocked(record)

    def upsert_and_record_operation(
        self, record: IntegrationRecord, action: str, actor: str, result: OperationResult
    ) -> None:
        """Persist a state update and its journal row as one transaction."""
        with self._transaction():
            self._upsert_unlocked(record)
            self._insert_operation_unlocked(record.id, action, actor, result)

    def commit_discovery(
        self,
        adapter_id: str,
        records: Sequence[IntegrationRecord],
        result: OperationResult,
    ) -> None:
        """Atomically commit a complete validated discovery snapshot and its journal row."""
        if result.status != "success":
            raise ValueError("discovery commit requires a successful operation result")
        ids: set[str] = set()
        for record in records:
            if record.adapter_id != adapter_id:
                raise ValueError("discovered record adapter ownership mismatch")
            if record.id in ids:
                raise ValueError(f"duplicate integration ID in discovery snapshot: {record.id}")
            ids.add(record.id)

        with self._transaction():
            # Validate every existing owner before writing any part of the snapshot.
            for record in records:
                self._assert_record_owner(record)
            for record in records:
                self._upsert_unlocked(record)
            self._insert_operation_unlocked(None, "discover", "system", result)

    def get(self, integration_id: str) -> IntegrationRecord | None:
        with self._lock:
            row = self._db.execute(
                "SELECT record_json FROM integrations WHERE id = ?", (integration_id,)
            ).fetchone()
        return IntegrationRecord.from_dict(json.loads(row["record_json"])) if row else None

    def list(self) -> tuple[IntegrationRecord, ...]:
        with self._lock:
            rows = self._db.execute(
                "SELECT record_json FROM integrations ORDER BY id"
            ).fetchall()
        return tuple(IntegrationRecord.from_dict(json.loads(row["record_json"])) for row in rows)

    def record_operation(
        self, integration_id: str | None, action: str, actor: str, result: OperationResult
    ) -> None:
        with self._transaction():
            self._insert_operation_unlocked(integration_id, action, actor, result)

    def list_operations(
        self, integration_id: str | None = None
    ) -> tuple[dict[str, Any], ...]:
        query = (
            "SELECT operation_id, integration_id, action, actor, result_json "
            "FROM operations"
        )
        params: tuple[Any, ...] = ()
        if integration_id is not None:
            query += " WHERE integration_id = ?"
            params = (integration_id,)
        query += " ORDER BY sequence"
        with self._lock:
            rows = self._db.execute(query, params).fetchall()
        return tuple(
            {
                "operation_id": row["operation_id"],
                "integration_id": row["integration_id"],
                "action": row["action"],
                "actor": row["actor"],
                "result": json.loads(row["result_json"]),
            }
            for row in rows
        )
