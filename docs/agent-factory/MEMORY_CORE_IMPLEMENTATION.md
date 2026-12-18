# UAT Memory Core — implementation status

## Stage 1 — identity foundation

Versioned identity metadata is layered onto the existing Telegram Task Store database. It does not create a replacement task database or merge Sleepytoken's independent task lifecycle store. Canonical IDs use `prj_`, `tsk_`, `agt_`, and `run_`; `memory_id_map` maps source-local aliases.

## Stage 2 — Event & Knowledge Store

Migration 2 adds:
- `memory_events`: structured append-only events scoped by project, task, agent and run.
- `memory_knowledge`: append-only knowledge, decisions and facts with confidence, provenance, metadata and optional task/agent links.
- SQLite triggers reject UPDATE and DELETE on both journals. Corrections are new records, preserving the audit trail.
- Scoped read methods provide bounded event history and active knowledge search.

The store remains on an existing Task Store database. No separate task database, model inference, background ingestion or service operation is introduced.

## Limitations / next stages

Memory API transport, bounded Context Engine, legacy-store adapters and runtime recovery remain future stages. Retrieval currently uses project/task filters and SQLite LIKE matching, not semantic/vector search. Ingestion adapters must map and validate legacy IDs before recording events or knowledge.
