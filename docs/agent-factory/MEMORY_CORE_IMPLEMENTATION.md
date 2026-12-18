# UAT Memory Core — implementation status

## Stage 1 — identity foundation

Versioned identity metadata is layered onto the existing Telegram Task Store database. It does not create a replacement task database or merge Sleepytoken's independent task lifecycle store. Canonical IDs use `prj_`, `tsk_`, `agt_`, and `run_`; `memory_id_map` maps source-local aliases.

## Stage 2 — Event & Knowledge Store

Migration 2 adds:
- `memory_events`: structured append-only events scoped by project, task, agent and run.
- `memory_knowledge`: append-only knowledge, decisions and facts with confidence, provenance, metadata and optional task/agent links.
- SQLite triggers reject UPDATE and DELETE on both journals. Corrections are new records, preserving the audit trail.
- Scoped read methods provide bounded event history and project/task-filtered knowledge search.

## Stage 3 — Memory API

`MemoryAPI` is the stable synchronous application-facing facade over an initialized `MemoryStore`. It exposes:
- canonical project/task/agent/run registration and legacy-ID mapping;
- append-only event writes and bounded event listing;
- knowledge/decision/fact writes and bounded, project-scoped search;
- read-only schema-version reporting.

The facade deliberately does not create or own a database, duplicate task lifecycle state, run background jobs, or invoke models. Consumers inject the existing `MemoryStore` instance. Errors and validation from the storage layer are preserved rather than silently swallowed.

## Limitations / next stages

The API is currently an in-process Python interface, not an HTTP service. Context Engine, legacy-store runtime adapters and restart/recovery integration remain future stages. Retrieval uses project/task filters and SQLite LIKE matching, not semantic/vector search. Ingestion adapters must map and validate legacy IDs before recording events or knowledge.
