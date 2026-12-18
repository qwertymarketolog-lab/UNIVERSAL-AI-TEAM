# UAT Task Ledger
**Document ID:** UAT-DOC-011  
**Status:** INITIAL REGISTER — reconcile with repository task files  
**Last updated:** 2026-12-18

## Purpose
Single index of active, blocked, completed, and accepted work. This ledger tracks status; task-specific documents remain the detailed source for scope and acceptance criteria.

## Rules
- Never create a duplicate task ID. Search this ledger and `tasks/` first.
- One task has one accountable coordinator; specialists may own bounded subtasks.
- A task is COMPLETE only when acceptance evidence is attached. ACCEPTED is separate from COMPLETE.
- A task is not reopened merely because a new model/session starts.
- Reopen only when requirements change, evidence becomes invalid, a regression appears, or the owner requests it.
- Update this ledger at task start, material scope change, blocker, completion, and handoff.
- Preserve historical entries; append status events rather than erasing history.

## Initial task register
| Task ID | Name | Status | Dependencies | Next action |
|---|---|---|---|---|
| TASK-005 | UAT Live Integration Verification | HOLD / evidence refresh needed | Provider access, runtime authorization | Reconcile original task document and latest runtime evidence |
| TASK-006 | Hydra 1 Flash Integration | HOLD / research unresolved | Exact product identity, official source/licence | Identify product and research official sources; no install |
| TASK-007 | Unified Catalog Reconciliation | REPORTED IMPLEMENTED / runtime HOLD | Hub activation | Verify seed, persisted store, Gateway response separately |
| TASK-008 | OpenCode Live Hub Connection | REPORTED OPEN | Owner approval for global config/restart | Verify provider discovery after approved activation |
| TASK-009 | Knowledge Core & Governance Foundation | IMPLEMENTED — 15 docs installed, 0 conflicts | TASK-011 verification | Validate cross-links and refresh operational facts |
| TASK-010 | Continuous Execution & Coordination Core | PROPOSED | TASK-009 baseline | Design task ledger, audit registry, handoff and dependency protocol |
| TASK-011 | UAT Implementation Verification & Knowledge Core Installation | COMPLETE / TESTED (runtime HOLD) | TASK-009 baseline | Full target suite 468 passed + 169 subtests; proceed to TASK-012 controlled activation |
| TASK-012 | Controlled Live Activation — Model Hub 46 + OpenCode Gateway | COMPLETE / CATALOG_VERIFIED (runtime HOLD) | TASK-011 complete | Owner must run `bash scripts/activate-model-hub-46.sh` + `bash scripts/connect-opencode-uatmodelhub.sh` + restart OpenCode (bash/curl/restart denied in agent session) |

## Task status vocabulary
`PROPOSED`, `READY`, `IN_PROGRESS`, `BLOCKED`, `HOLD`, `IMPLEMENTED`, `TESTED`, `RUNTIME_VERIFIED`, `COMPLETE`, `ACCEPTED`, `CANCELLED`, `SUPERSEDED`.

A status may include multiple dimensions, e.g. `IMPLEMENTED / RUNTIME HOLD`. Do not compress materially different states into "done".

## Task entry template
```markdown
### TASK-NNN — Title
- Status:
- Coordinator:
- Objective:
- Scope / non-goals:
- Dependencies:
- Acceptance criteria:
- Evidence:
- Blockers:
- Last meaningful change:
- Next safe action:
- Related ADRs / issues / audits:
```

## TASK-012 — Controlled Live Activation — Model Hub 46 + OpenCode Gateway
- Status: **COMPLETE / CATALOG_VERIFIED (runtime HOLD)**
- Coordinator: AI (agent session)
- Objective: Verify 46/46 Seed ↔ OpenCode reconciliation, document verified state
- Scope / non-goals:
  - Verified: Seed catalog 46 models, OpenCode provider 46 declared models, Seed↔OpenCode reconciliation (PASS).
  - Not verified: Provider runtime inference, dispatcher routing, AnyModel/WAF, paid inference.
- Dependencies: TASK-011 complete (test suite 468 passed + 169 subtests)
- Acceptance criteria:
  - 46 models in seed catalog.
  - 46 unique IDs in Model Hub `/v1/models`.
  - 46 declared models in OpenCode provider `uatmodelhub`.
  - Seed↔OpenCode reconciliation: SEED_COUNT=46, OPENCODE_COUNT=46, MISSING_COUNT=0, EXTRA_COUNT=0, DUPLICATE_OUTPUT_LINES=0.
- Evidence:
  - `registry/catalog-seed.json`: 46 models.
  - `opencode models uatmodelhub`: 46 models.
  - Activation scripts: `scripts/activate-model-hub-46.sh`, `scripts/connect-opencode-uatmodelhub.sh`.
- Blockers: none for catalog verification; runtime HOLD pending owner-controlled restart
- Last meaningful change: 2026-12-18 — CATALOG_VERIFIED status assigned
- Next safe action: owner runs scripts + restarts OpenCode, then verifies runtime state
- Related ADRs / issues / audits: SYSTEM-STATE.md, KNOWN-ISSUES.md, AGENT-HANDOFF.md
