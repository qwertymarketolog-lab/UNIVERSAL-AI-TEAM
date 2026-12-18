# TASK-008 — Continuous Digital Company Operating Loop

**Status:** PROPOSED / DOCUMENTATION BASELINE CREATED  
**Priority:** HIGH  
**Owner:** Project owner  
**Lead:** Coordinator  
**Architecture:** `architecture/CONTINUOUS_DIGITAL_COMPANY.md`  
**Governance repository:** `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`

## Objective

Design and incrementally implement a persistent, stateful operating loop for UNIVERSAL-AI-TEAM. The team must resume from durable organizational state rather than treating every session as a blank start.

The human daily-routine analogy means continuity of mission, obligations, context, schedule and follow-through. It does not imply machine consciousness or unrestricted autonomy.

## Scope

- Daily startup/orientation/plan/execute/verify/learn/checkpoint cycle.
- Durable project, role, task, event, decision, knowledge and evidence records.
- A single canonical task backend (decision required before implementation).
- Scheduler and event intake with idempotency and stale/offline reporting.
- Context assembly for fresh sessions and child agents.
- Role contracts based on deliverables, acceptance criteria, tools and permissions.
- Outcome-based productivity and token/cost accounting.
- Approval-bound execution, audit, cancellation and recovery.

## Out of scope

- Replacing Model Hub or OpenCode.
- Assuming a specific task database or calendar provider before an ADR.
- Starting or modifying host services, installing packages, changing permissions or exposing network ports.
- Unrestricted autonomous shell, project writes, deployments, external messages or spending.
- Copying third-party code or materials without license verification.

## Implementation sequence

### A. Architecture and records
- [ ] Review continuous-organization architecture against current AI_MANIFEST, SYSTEM_ARCHITECTURE and CONTROL_PLANE.
- [ ] Define schemas for task, role, event, assignment, run, checkpoint, evidence and cost.
- [ ] Decide canonical task backend and event/calendar source through ADR.
- [ ] Define retention, backup, restore and stale-state rules.

### B. Read-only daily continuity
- [ ] Build context assembler from manifest, registries, project instructions, active tasks, decisions and last checkpoint.
- [ ] Prove fresh primary session and child agents load the correct context.
- [ ] Generate a read-only morning briefing: priorities, deadlines, blockers, previous checkpoint and unknowns.
- [ ] Generate end-of-cycle checkpoint and summary.
- [ ] Ensure offline host/runtime is reported as offline/stale, never as healthy.

### C. Durable event loop
- [ ] Implement scheduler/event intake after backend decision.
- [ ] Add idempotency keys, deduplication, retries with limits, timeout and cancellation.
- [ ] Add event journal and append-oriented audit records.
- [ ] Test restart recovery, duplicate events, partial failure and restore from backup.

### D. Bounded execution
- [ ] Connect coordinator to Model Hub and OpenCode through explicit capability adapters.
- [ ] Enforce task-scoped filesystem/tool boundaries and least privilege.
- [ ] Require exact-action approval for project writes, service changes, publication, merge, deploy, spending and external communications.
- [ ] Add independent QA and evidence-backed task closure.

### E. Outcome economics
- [ ] Record technical, substantive and outcome acceptance separately.
- [ ] Count tokens/cost across failed and successful attempts.
- [ ] Measure cost per accepted outcome, latency, owner intervention time, rework and blocked time.
- [ ] Create a reproducible benchmark suite for our actual roles and workloads.
- [ ] Compare models/routing policies only under matched tasks and acceptance criteria.

## Acceptance criteria

- A fresh session reconstructs current organizational state from canonical sources.
- Restart does not lose active tasks, event history or checkpoint.
- Daily briefing includes priorities, deadlines, blockers, evidence freshness and next actions.
- Every task has one accountable lead and explicit role-level deliverables.
- Duplicate scheduler events do not duplicate side effects.
- Missing or stale sources trigger UNKNOWN/HOLD rather than fabricated state.
- No mutating action occurs without its required exact approval.
- Results can be traced from task → run → model/agent → raw evidence → QA verdict → cost.
- Backup restore and stop/cancel paths are tested.
- Runtime deployment is not claimed until end-to-end evidence is attached.

## Research inputs

- Digital Company Field Notes: https://github.com/kdesyatkin-code/digital-company-field-notes
- Tokenomics: https://doi.org/10.5281/zenodo.24912498
- Seven hypotheses: https://doi.org/10.5281/zenodo.24987108
- PDK-001 dataset: https://doi.org/10.5281/zenodo.24907705
- Inference benchmarks: https://github.com/kdesyatkin-code/dgx-spark-inference-benchmarks

Research hypotheses and hardware-specific measurements are inputs for evaluation, not assumed facts about our runtime. Verify licenses per asset before copying or redistributing any third-party content/code.

## Initial permission

Documentation and planning only. Runtime implementation, host changes, project repository writes, services, deployment and external side effects require separate explicit owner approval for exact scope.
