# UAT Master Roadmap
**Document ID:** UAT-DOC-010  
**Status:** PROPOSED ROADMAP — sequence is guidance, not an authorization to perform restricted actions  
**Last updated:** 2026-12-18

## North Star
A reliable human-governed AI team that retains context, coordinates specialized agents, executes through one governed path, and proves outcomes.

## Workstreams and dependencies

### R0.1 — Continuous execution governance (TASK-010)
- Add `TASK-LEDGER.md`, `AUDIT-REGISTRY.md`, `AGENT-HANDOFF.md`, `DEPENDENCY-GRAPH.md`, and `EXECUTION-PROTOCOL.md`.
- Make audit reuse dependent on unchanged source state, scope, requirements, and evidence freshness.
- Add context bootstrap and evidence-based task transitions.
- Keep coordination separate from the single Dispatcher.
- Acceptance: a new agent can resume a task from repository records without re-questioning the owner or repeating valid audits.


### R0 — Knowledge and governance foundation
- TASK-009: establish documents, IDs, context recovery, issue register, change/dependency log, and GitHub sync plan.
- Acceptance: documents are non-duplicative, status-labelled, internally linked, and installed locally without overwriting existing work.
- Dependency: inspect local docs tree and reconcile any existing equivalents.

### R1 — Model Hub activation and OpenCode discovery
- Resolve reported 8-versus-46 discrepancy.
- Verify seed, persisted catalog, `/v1/models`, and OpenCode discovery as separate checkpoints.
- Prepare secure token handoff.
- Global config changes and service restarts require owner authorization.
- Acceptance: exact Gateway response count and OpenCode visibility; no claim of inference readiness from catalog alone.

### R2 — Provider routing and admission
- OpenCode, AnyModel, Beget remain distinct provider routes under one policy/Dispatcher.
- Confirm price, quota, availability, health, and authorization.
- AnyModel WAF block requires provider-side resolution.
- Acceptance: deterministic admission tests plus authorized live checks where possible.

### R3 — Sleepytoken bridge
- Implement CLI bridge to existing adapter.
- Verify command contract, task IDs, retry/resume/history, failure handling, and no provider bypass.
- Acceptance: automated tests and controlled non-paid local integration.

### R4 — Command Center
- Obtain authoritative 16-module specification.
- Reconcile current management server and legacy server/port conflict.
- Implement real-data modules, localization, and themes.
- Acceptance: every module reports provenance and UNKNOWN accurately.

### R5 — Hydra research and optional integration
- Identify exact Hydra product.
- Verify official repository, version, licence, deployment model, API, requirements, and security.
- Design integration only after evidence.
- Acceptance: research dossier and ADR; installation is a separate approval.

### R6 — UAT Orchestrator
- Define coordination contracts, task ownership, dependency graph, shared context loading, and conflict prevention.
- Do not create a second execution path.
- Acceptance: orchestrator delegates to existing Dispatcher and produces traceable task records.

### R7 — Reliability and continuous improvement
- Add health, observability, budget controls, audit logs, recovery, and complexity management.
- Acceptance: fault-injection tests, recovery evidence, and owner-approved operational policy.

## Critical path
R0 -> R1 -> R2 -> R3/R4 -> R5 (optional, research-gated) -> R6 -> R7.
Independent work may proceed in parallel when boundaries are explicit.

## Change/dependency log
| ID | Date | Change / dependency | Status |
|---|---|---|---|
| UAT-CHG-20261218-001 | 2026-12-18 | TASK-009 Knowledge Core baseline drafted from project context | PREPARED — local installation pending |
| UAT-DEP-001 | 2026-12-18 | Local docs tree inspection required before merge/install | OPEN |
| UAT-DEP-002 | 2026-12-18 | Authoritative TASK-005/006/007 and Command Center spec needed | OPEN |
| UAT-DEP-003 | 2026-12-18 | Hydra exact product identity and official source needed | OPEN |
| UAT-DEP-004 | 2026-12-18 | TASK-010 requires operationalizing ledger, audit reuse, handoff, dependency and execution protocol | OPEN |

## GitHub synchronization plan
1. Local repository is the working source for TASK-009 until owner selects the authoritative repository and branch.
2. Before synchronization, inspect remote tree and compare every document by path and content.
3. Produce a file-by-file sync manifest: CREATE, UPDATE-PROPOSAL, IDENTICAL, CONFLICT, SKIP.
4. Never overwrite a remote document blindly. Existing remote files require fetch, diff, and explicit reconciliation.
5. Do not create commits, branches, pull requests, or push changes without separate owner authorization.
6. After authorization, publish the reviewed document set to the owner-designated repository/branch and record commit SHA and links.
7. Keep local and remote sync status visible in this roadmap.

## Release gates
A roadmap item is not complete until its acceptance criteria have evidence. A phase report alone does not satisfy acceptance.
