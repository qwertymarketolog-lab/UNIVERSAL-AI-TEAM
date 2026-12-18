# UAT Memory Core — implementation status

## Foundation (TASK-MEMORY-001, stage 1)

The first runtime slice is implemented in `integrations/memory_core/`.

- `MemoryStore` adds versioned identity metadata to an already-existing SQLite database containing the canonical Telegram Task Store `tasks` table.
- It does not create a database, task lifecycle table, or replacement Task Store.
- Canonical IDs are namespaced as `prj_`, `tsk_`, `agt_`, and `run_`.
- `memory_id_map` preserves source-local identifiers with a source-system namespace and rejects conflicting mappings.
- Existing task rows and schemas are not rewritten. Sleepytoken remains a separate source system and is not merged by this migration.

## Explicit limitations

This stage provides identity and migration foundation only. Event journal, knowledge/decision records, Memory API, Context Engine, source adapters and runtime recovery are subsequent stages. The store is not yet wired into Telegram, Worker, Sleepytoken or the six OpenCode teams. No model inference or service operation is performed by this module.

## Database placement

Pass the existing Telegram Task Store database path to `MemoryStore`. Do not point it at the Sleepytoken database or a new path. The constructor fails closed if the file or legacy `tasks` table is absent.
