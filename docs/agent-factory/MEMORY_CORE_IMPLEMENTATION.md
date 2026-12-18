# UAT Memory Core — implementation status

## Stage 1 — identity foundation

Versioned identity metadata is layered onto the existing Telegram Task Store database. It does not create a replacement task database or merge Sleepytoken's independent task lifecycle store. Canonical IDs use `prj_`, `tsk_`, `agt_`, and `run_`; `memory_id_map` maps source-local aliases.

## Stage 2 — Event & Knowledge Store

Migration 2 adds append-only `memory_events` and `memory_knowledge` tables, project/task indexes, and SQLite triggers rejecting UPDATE and DELETE. Corrections are new records. Retrieval is project-scoped and bounded.

## Stage 3 — Memory API

`MemoryAPI` is the stable synchronous application-facing facade over an initialized `MemoryStore`. It exposes canonical identity registration, legacy-ID mapping, event and knowledge writes, bounded reads, and schema-version reporting. It creates no database, duplicates no task lifecycle state, and runs no background jobs or model calls.

## Stage 4 — Context Engine

`ContextEngine` builds a deterministic, project-isolated context bundle from the Memory API. It ranks task-specific knowledge ahead of project-wide knowledge, prioritizes decisions, includes recent events, and enforces a hard character budget using a conservative estimate of four characters per token. It returns both structured inclusion metadata and a ready-to-insert text block. Limits are validated; no model calls, vector database, or background process is introduced.

The token count is an approximation, not a model-specific tokenizer guarantee. The caller must reserve prompt space for system instructions and the current user request.

## Remaining stages

Runtime adapters for the existing Task Store, Worker and Sleepytoken, plus restart/recovery validation, remain future work. Retrieval uses SQLite filters and deterministic ranking, not semantic/vector search.
