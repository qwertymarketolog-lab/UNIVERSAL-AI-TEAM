"""Shared-memory identity foundation for UAT.

This module adds identity and legacy-ID mapping tables to the existing Telegram
Task Store SQLite database. It deliberately does not create or own task lifecycle
tables and does not merge the independent Sleepytoken database.
"""
from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 2
ENTITY_TYPES = frozenset({"project", "task", "agent", "run"})
ID_PREFIXES = {"project": "prj_", "task": "tsk_", "agent": "agt_", "run": "run_"}


class MemoryStoreError(RuntimeError):
    """Base error for memory persistence."""


class IdentityConflict(MemoryStoreError):
    """A legacy identity is already bound to a different canonical identity."""


class MemoryStore:
    """Identity registry layered onto an existing SQLite task database.

    The database must already exist and contain the legacy `tasks` table.
    This prevents accidental creation of a fourth, competing task database.
    """

    def __init__(self, database: str | Path, *, timeout: float = 10.0) -> None:
        self.database = Path(database).expanduser()
        if not self.database.is_file():
            raise FileNotFoundError(
                "existing Task Store database is required; MemoryStore never creates a new database"
            )
        self.timeout = timeout
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        previous_umask = os.umask(0o077)
        try:
            conn = sqlite3.connect(self.database, timeout=self.timeout)
        finally:
            os.umask(previous_umask)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self._connect() as conn:
            legacy_tasks = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'"
            ).fetchone()
            if legacy_tasks is None:
                raise MemoryStoreError(
                    "database is not the canonical Task Store: required tasks table is missing"
                )
            # Serialize concurrent first-start migrations and keep DDL + version row atomic.
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS memory_schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                )
            """)
            current = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS version FROM memory_schema_migrations"
            ).fetchone()["version"]
            if current > SCHEMA_VERSION:
                raise MemoryStoreError(
                    f"database memory schema {current} is newer than supported {SCHEMA_VERSION}"
                )
            if current < 1:
                statements = (
                    """CREATE TABLE memory_projects (
                        project_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        repository_uri TEXT,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                    )""",
                    """CREATE TABLE memory_tasks (
                        task_id TEXT PRIMARY KEY,
                        project_id TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        FOREIGN KEY(project_id) REFERENCES memory_projects(project_id)
                    )""",
                    "CREATE INDEX idx_memory_tasks_project ON memory_tasks(project_id)",
                    """CREATE TABLE memory_agents (
                        agent_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        role TEXT,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                    )""",
                    """CREATE TABLE memory_runs (
                        run_id TEXT PRIMARY KEY,
                        task_id TEXT NOT NULL,
                        agent_id TEXT,
                        started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        FOREIGN KEY(task_id) REFERENCES memory_tasks(task_id),
                        FOREIGN KEY(agent_id) REFERENCES memory_agents(agent_id)
                    )""",
                    "CREATE INDEX idx_memory_runs_task ON memory_runs(task_id)",
                    """CREATE TABLE memory_id_map (
                        mapping_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        entity_type TEXT NOT NULL CHECK(entity_type IN ('project','task','agent','run')),
                        source_system TEXT NOT NULL,
                        legacy_id TEXT NOT NULL,
                        canonical_id TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        UNIQUE(entity_type, source_system, legacy_id)
                    )""",
                    """CREATE INDEX idx_memory_id_map_canonical
                        ON memory_id_map(entity_type, canonical_id)"""
                )
                for statement in statements:
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO memory_schema_migrations(version) VALUES (1)"
                )

            if current < 2:
                statements = (
                    """CREATE TABLE memory_events (
                        event_id TEXT PRIMARY KEY, project_id TEXT, task_id TEXT,
                        agent_id TEXT, run_id TEXT, event_type TEXT NOT NULL,
                        payload_json TEXT NOT NULL DEFAULT '{}',
                        occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        FOREIGN KEY(project_id) REFERENCES memory_projects(project_id),
                        FOREIGN KEY(task_id) REFERENCES memory_tasks(task_id),
                        FOREIGN KEY(agent_id) REFERENCES memory_agents(agent_id),
                        FOREIGN KEY(run_id) REFERENCES memory_runs(run_id)
                    )""",
                    "CREATE INDEX idx_memory_events_project_time ON memory_events(project_id, occurred_at)",
                    "CREATE INDEX idx_memory_events_task_time ON memory_events(task_id, occurred_at)",
                    """CREATE TABLE memory_knowledge (
                        knowledge_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                        task_id TEXT, created_by TEXT,
                        kind TEXT NOT NULL CHECK(kind IN ('knowledge','decision','fact')),
                        title TEXT NOT NULL, content TEXT NOT NULL,
                        confidence REAL NOT NULL DEFAULT 1.0 CHECK(confidence >= 0.0 AND confidence <= 1.0),
                        source TEXT, metadata_json TEXT NOT NULL DEFAULT '{}',
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        FOREIGN KEY(project_id) REFERENCES memory_projects(project_id),
                        FOREIGN KEY(task_id) REFERENCES memory_tasks(task_id),
                        FOREIGN KEY(created_by) REFERENCES memory_agents(agent_id)
                    )""",
                    "CREATE INDEX idx_memory_knowledge_project_kind ON memory_knowledge(project_id, kind, created_at)",
                    "CREATE INDEX idx_memory_knowledge_task ON memory_knowledge(task_id)",
                    """CREATE TRIGGER memory_events_no_update BEFORE UPDATE ON memory_events
                       BEGIN SELECT RAISE(ABORT, 'memory_events is append-only'); END""",
                    """CREATE TRIGGER memory_events_no_delete BEFORE DELETE ON memory_events
                       BEGIN SELECT RAISE(ABORT, 'memory_events is append-only'); END""",
                    """CREATE TRIGGER memory_knowledge_no_update BEFORE UPDATE ON memory_knowledge
                       BEGIN SELECT RAISE(ABORT, 'memory_knowledge is append-only'); END""",
                    """CREATE TRIGGER memory_knowledge_no_delete BEFORE DELETE ON memory_knowledge
                       BEGIN SELECT RAISE(ABORT, 'memory_knowledge is append-only'); END"""
                )
                for statement in statements:
                    conn.execute(statement)
                conn.execute("INSERT INTO memory_schema_migrations(version) VALUES (2)")

    @staticmethod
    def new_id(entity_type: str) -> str:
        if entity_type not in ENTITY_TYPES:
            raise ValueError(f"unsupported entity type: {entity_type}")
        return ID_PREFIXES[entity_type] + uuid.uuid4().hex

    def register_project(self, name: str, repository_uri: str | None = None) -> str:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("project name is required")
        project_id = self.new_id("project")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memory_projects(project_id,name,repository_uri) VALUES (?,?,?)",
                (project_id, name.strip(), repository_uri),
            )
        return project_id

    def register_task(self, project_id: str) -> str:
        with self._connect() as conn:
            if conn.execute(
                "SELECT 1 FROM memory_projects WHERE project_id=?", (project_id,)
            ).fetchone() is None:
                raise KeyError(f"unknown project_id: {project_id}")
            task_id = self.new_id("task")
            conn.execute(
                "INSERT INTO memory_tasks(task_id,project_id) VALUES (?,?)",
                (task_id, project_id),
            )
        return task_id

    def register_agent(self, name: str, role: str | None = None) -> str:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("agent name is required")
        agent_id = self.new_id("agent")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memory_agents(agent_id,name,role) VALUES (?,?,?)",
                (agent_id, name.strip(), role),
            )
        return agent_id

    def register_run(self, task_id: str, agent_id: str | None = None) -> str:
        run_id = self.new_id("run")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memory_runs(run_id,task_id,agent_id) VALUES (?,?,?)",
                (run_id, task_id, agent_id),
            )
        return run_id

    def map_legacy_id(
        self, entity_type: str, source_system: str, legacy_id: str,
        canonical_id: str,
    ) -> str:
        """Bind a source-local ID once; repeated identical mappings are idempotent."""
        if entity_type not in ENTITY_TYPES:
            raise ValueError(f"unsupported entity type: {entity_type}")
        if not all(isinstance(v, str) and v.strip() for v in
                   (source_system, legacy_id, canonical_id)):
            raise ValueError("source_system, legacy_id and canonical_id are required")
        with self._connect() as conn:
            by_legacy = conn.execute(
                """SELECT canonical_id FROM memory_id_map
                   WHERE entity_type=? AND source_system=? AND legacy_id=?""",
                (entity_type, source_system, legacy_id),
            ).fetchone()
            if by_legacy:
                if by_legacy["canonical_id"] != canonical_id:
                    raise IdentityConflict("legacy ID is already mapped to another canonical ID")
                return canonical_id
            conn.execute(
                """INSERT INTO memory_id_map
                   (entity_type,source_system,legacy_id,canonical_id)
                   VALUES (?,?,?,?)""",
                (entity_type, source_system, legacy_id, canonical_id),
            )
        return canonical_id

    def resolve_legacy_id(
        self, entity_type: str, source_system: str, legacy_id: str,
    ) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT canonical_id FROM memory_id_map
                   WHERE entity_type=? AND source_system=? AND legacy_id=?""",
                (entity_type, source_system, legacy_id),
            ).fetchone()
        return row["canonical_id"] if row else None


    def append_event(self, event_type: str, *, project_id: str | None = None,
                     task_id: str | None = None, agent_id: str | None = None,
                     run_id: str | None = None, payload: dict | None = None) -> str:
        """Append one immutable structured event."""
        import json
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type is required")
        if payload is not None and not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        try:
            encoded = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must be JSON serializable") from exc
        event_id = "evt_" + uuid.uuid4().hex
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO memory_events
                   (event_id,project_id,task_id,agent_id,run_id,event_type,payload_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (event_id, project_id, task_id, agent_id, run_id, event_type.strip(), encoded),
            )
        return event_id

    def record_knowledge(self, project_id: str, kind: str, title: str, content: str, *,
                         task_id: str | None = None, created_by: str | None = None,
                         confidence: float = 1.0, source: str | None = None,
                         metadata: dict | None = None) -> str:
        """Append knowledge, decision or fact. Corrections are new records."""
        import json
        if kind not in {"knowledge", "decision", "fact"}:
            raise ValueError("kind must be knowledge, decision, or fact")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title is required")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content is required")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError("metadata must be a JSON object")
        try:
            encoded = json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError) as exc:
            raise ValueError("metadata must be JSON serializable") from exc
        knowledge_id = "knw_" + uuid.uuid4().hex
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO memory_knowledge
                   (knowledge_id,project_id,task_id,created_by,kind,title,content,
                    confidence,source,metadata_json) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (knowledge_id, project_id, task_id, created_by, kind, title.strip(),
                 content.strip(), float(confidence), source, encoded),
            )
        return knowledge_id

    def search_knowledge(self, project_id: str, *, query: str | None = None,
                         kind: str | None = None, task_id: str | None = None,
                         limit: int = 20) -> list[dict]:
        """Search active records within a project using bounded SQLite filtering."""
        import json
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if kind is not None and kind not in {"knowledge", "decision", "fact"}:
            raise ValueError("unsupported knowledge kind")
        sql = """SELECT knowledge_id,project_id,task_id,created_by,kind,title,content,
                        confidence,source,metadata_json,created_at
                 FROM memory_knowledge WHERE project_id=?"""
        args: list = [project_id]
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        if task_id:
            sql += " AND task_id=?"
            args.append(task_id)
        if query:
            sql += " AND (title LIKE ? OR content LIKE ?)"
            args.extend([f"%{query}%", f"%{query}%"])
        sql += " ORDER BY created_at DESC, knowledge_id DESC LIMIT ?"
        args.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["metadata"] = json.loads(item.pop("metadata_json"))
            result.append(item)
        return result

    def list_events(self, project_id: str, *, task_id: str | None = None,
                    event_type: str | None = None, limit: int = 100) -> list[dict]:
        """List project events in chronological order."""
        import json
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        sql = """SELECT event_id,project_id,task_id,agent_id,run_id,event_type,
                        payload_json,occurred_at FROM memory_events WHERE project_id=?"""
        args: list = [project_id]
        if task_id:
            sql += " AND task_id=?"
            args.append(task_id)
        if event_type:
            sql += " AND event_type=?"
            args.append(event_type)
        sql += " ORDER BY occurred_at DESC, rowid DESC LIMIT ?"
        args.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        # Select the newest bounded window, then expose it in chronological order.
        rows = list(reversed(rows))
        result = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            result.append(item)
        return result

    def schema_version(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version),0) AS version FROM memory_schema_migrations"
            ).fetchone()
        return int(row["version"])
