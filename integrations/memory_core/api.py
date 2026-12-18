"""Stable application-facing API for UAT shared memory.

MemoryAPI is a thin, synchronous facade over the existing MemoryStore. It owns
no database connection, task lifecycle, background worker, or model calls.
"""
from __future__ import annotations

from typing import Any

from .store import MemoryStore


class MemoryAPI:
    """Single application contract for identity, events and knowledge."""

    def __init__(self, store: MemoryStore) -> None:
        if not isinstance(store, MemoryStore):
            raise TypeError("store must be an initialized MemoryStore")
        self._store = store

    @property
    def schema_version(self) -> int:
        """Current shared-memory schema version."""
        return self._store.schema_version()

    def register_project(self, name: str, repository_uri: str | None = None) -> str:
        return self._store.register_project(name, repository_uri)

    def register_task(self, project_id: str) -> str:
        return self._store.register_task(project_id)

    def register_agent(self, name: str, role: str | None = None) -> str:
        return self._store.register_agent(name, role)

    def register_run(self, task_id: str, agent_id: str | None = None) -> str:
        return self._store.register_run(task_id, agent_id)

    def map_legacy_id(
        self, entity_type: str, source_system: str, legacy_id: str,
        canonical_id: str,
    ) -> str:
        return self._store.map_legacy_id(
            entity_type, source_system, legacy_id, canonical_id
        )

    def resolve_legacy_id(
        self, entity_type: str, source_system: str, legacy_id: str,
    ) -> str | None:
        return self._store.resolve_legacy_id(entity_type, source_system, legacy_id)

    def append_event(
        self, event_type: str, *, project_id: str | None = None,
        task_id: str | None = None, agent_id: str | None = None,
        run_id: str | None = None, payload: dict[str, Any] | None = None,
    ) -> str:
        return self._store.append_event(
            event_type, project_id=project_id, task_id=task_id,
            agent_id=agent_id, run_id=run_id, payload=payload,
        )

    def record_knowledge(
        self, project_id: str, kind: str, title: str, content: str, *,
        task_id: str | None = None, created_by: str | None = None,
        confidence: float = 1.0, source: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        return self._store.record_knowledge(
            project_id, kind, title, content, task_id=task_id,
            created_by=created_by, confidence=confidence, source=source,
            metadata=metadata,
        )

    def search_knowledge(
        self, project_id: str, *, query: str | None = None,
        kind: str | None = None, task_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        return self._store.search_knowledge(
            project_id, query=query, kind=kind, task_id=task_id, limit=limit
        )

    def list_events(
        self, project_id: str, *, task_id: str | None = None,
        event_type: str | None = None, limit: int = 100,
    ) -> list[dict[str, Any]]:
        return self._store.list_events(
            project_id, task_id=task_id, event_type=event_type, limit=limit
        )
