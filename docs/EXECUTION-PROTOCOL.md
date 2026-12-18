# UAT Continuous Execution Protocol
**Document ID:** UAT-DOC-015  
**Status:** PROPOSED BASELINE — intended foundation for TASK-010  
**Last updated:** 2026-12-18

## 1. Objective
Replace repeated planning/auditing cycles with controlled, evidence-based progress through the existing UAT architecture.

## 2. Standard execution loop
1. **Recover context:** load the Knowledge Core startup pack.
2. **Select work:** choose the highest-priority READY task whose dependencies are satisfied.
3. **Check prior work:** inspect TASK-LEDGER and AUDIT-REGISTRY; reuse valid evidence.
4. **Set boundaries:** define exact files, interfaces, permissions, non-goals, and rollback.
5. **Execute:** assign bounded work to specialists; coordinator maintains one task state.
6. **Verify proportionately:** run tests and audits selected from the dependency graph, not a full project audit by default.
7. **Record:** update task status, evidence, issues, state, and handoff.
8. **Continue:** proceed to the next READY task when authorization permits; escalate only genuine owner decisions.

## 3. Audit selection
Choose audit scope based on:
- changed files and their dependencies;
- changed requirements;
- security/cost/authorization impact;
- previous evidence validity.

A full-system audit is reserved for major architecture changes, release gates, incidents, or explicit owner request.

## 4. Completion gates
A task may progress through:
`PROPOSED -> READY -> IN_PROGRESS -> IMPLEMENTED -> TESTED -> RUNTIME_VERIFIED -> COMPLETE -> ACCEPTED`.

Not every task needs runtime verification; the task specification must define its appropriate gate. Never skip a required gate or imply that one gate proves another.

## 5. Authorization gate
Before an action, classify it:
- **Routine local reversible work:** allowed only if within task scope.
- **Global config, active service restart, credential change, paid inference, external publication, destructive action:** owner authorization required.
- **Forbidden by standing policy:** do not perform, even if a task plan suggests it.

Authorization must specify scope. Permission to edit local documentation does not authorize publishing it to GitHub.

## 6. Parallel agents
- Parallelize only independent tasks or non-overlapping file ownership.
- Coordinator assigns explicit file/component boundaries.
- Shared-file edits are serialized or reconciled before merge.
- Auditor is independent and receives requirements plus evidence, not merely the implementer's conclusion.
- Coordinator does not fabricate specialist participation.

## 7. Stop conditions
Stop only the affected work when:
- authorization is missing;
- a dependency is genuinely unavailable;
- evidence conflicts materially;
- a security/cost boundary is at risk;
- the task would require destructive or out-of-scope changes.

Continue other independent, authorized work. A blocker must name the exact dependency and next safe action.

## 8. Anti-loop rules
- Do not repeat a completed task because the model/session changed.
- Do not rerun an audit when its evidence remains valid.
- Do not ask the owner for facts already recorded.
- Do not produce another architecture plan when implementation is authorized and the next step is clear.
- Do not mark work complete based only on a plan, mock, or unexecuted command.
- Do not leave a task at “blocked” without recording a recovery path.

## 9. TASK-010 implementation target
TASK-010 should operationalize this protocol with:
- a task coordinator that reads/writes the ledger;
- dependency-aware task selection;
- audit reuse/invalidation logic;
- standardized agent handoffs;
- evidence references and status transitions;
- owner approval gates;
- no second Dispatcher, provider router, or execution queue.

The first implementation may be file-based. Do not introduce a database or autonomous background service until an ADR demonstrates necessity and the owner approves the operational risk.
