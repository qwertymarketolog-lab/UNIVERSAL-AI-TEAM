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

SCHEMA_VERSION = 1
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
                conn.executescript("""
                    CREATE TABLE memory_projects (
                        project_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        repository_uri TEXT,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                    );
                    CREATE TABLE memory_tasks (
                        task_id TEXT PRIMARY KEY,
                        project_id TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        FOREIGN KEY(project_id) REFERENCES memory_projects(project_id)
                    );
                    CREATE INDEX idx_memory_tasks_project ON memory_tasks(project_id);
                    CREATE TABLE memory_agents (
                        agent_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        role TEXT,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                    );
                    CREATE TABLE memory_runs (
                        run_id TEXT PRIMARY KEY,
                        task_id TEXT NOT NULL,
                        agent_id TEXT,
                        started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        FOREIGN KEY(task_id) REFERENCES memory_tasks(task_id),
                        FOREIGN KEY(agent_id) REFERENCES memory_agents(agent_id)
                    );
                    CREATE INDEX idx_memory_runs_task ON memory_runs(task_id);
                    CREATE TABLE memory_id_map (
                        mapping_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        entity_type TEXT NOT NULL CHECK(entity_type IN ('project','task','agent','run')),
                        source_system TEXT NOT NULL,
                        legacy_id TEXT NOT NULL,
                        canonical_id TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                        UNIQUE(entity_type, source_system, legacy_id),
                        UNIQUE(entity_type, canonical_id)
                    );
                    CREATE INDEX idx_memory_id_map_canonical
                        ON memory_id_map(entity_type, canonical_id);
                """)
                conn.execute(
                    "INSERT INTO memory_schema_migrations(version) VALUES (1)"
                )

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
            by_canonical = conn.execute(
                """SELECT source_system, legacy_id FROM memory_id_map
                   WHERE entity_type=? AND canonical_id=?""",
                (entity_type, canonical_id),
            ).fetchone()
            if by_canonical:
                raise IdentityConflict("canonical ID is already mapped from another legacy ID")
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

    def schema_version(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version),0) AS version FROM memory_schema_migrations"
            ).fetchone()
        return int(row["version"])
