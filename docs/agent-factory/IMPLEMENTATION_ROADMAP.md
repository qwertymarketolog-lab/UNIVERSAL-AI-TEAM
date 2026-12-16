# Implementation Roadmap

> Status: Proposed roadmap — no implementation is implied.

## Stage 0 — Architecture and repository reconciliation

**Goal:** turn this proposal into an implementable, repository-consistent specification.

- inventory current UAT Core, task store, Telegram bot, OpenCode dispatcher, model registry and governance;
- map existing capabilities to target components;
- identify duplicate services and authoritative state stores;
- validate security, approval and budget contracts against current governance;
- decide MVP boundaries and accepted ADRs;
- produce dependency graph, implementation tasks and test strategy.

Exit: independent architecture review PASS; unresolved decisions explicitly assigned to owner.

## Stage 1 — Durable Factory Core

Implement task records, event journal, lifecycle state machine, planner contract, policy integration and resumable orchestration. No autonomous source writes yet beyond bounded documentation/test tasks.

Exit: task creation, state persistence, cancellation, recovery and idempotency tests pass.

## Stage 2 — Executor and Workspace

Implement runtime adapter contract, OpenCode adapter, workspace isolation, baseline capture, path enforcement and artifact collection. Evaluate OpenHands as a separate adapter using the same acceptance suite.

Exit: one bounded repository task can be executed and safely recovered without touching unrelated dirty state.

## Stage 3 — Independent Verification

Implement Reviewer and QA handoffs, deterministic test runner, evidence store, findings lifecycle and Verification Gate. Add Security checks for scoped tasks.

Exit: Coder cannot self-approve; missing evidence produces UNKNOWN; findings drive bounded rework.

## Stage 4 — Controlled autonomy

Add bounded parallel jobs, model routing, failover, cost reservations, quotas, Telegram approvals and operational dashboard. Increase autonomy only for low-risk task classes with proven controls.

Exit: end-to-end task completes within budget, with owner approvals enforced and auditable evidence.

## Stage 5 — Learning and optimization

Aggregate quality/cost/latency metrics, evaluate routing policies offline, run shadow comparisons and propose improvements. Changes to critical policy remain human-approved.

Exit: routing improvements demonstrate statistically credible benefit without increased safety/quality regressions.

## Stage gates

Each stage requires:
- explicit scope and owner approval;
- threat/risk assessment;
- testable acceptance criteria;
- independent review;
- evidence and recovery plan;
- budget and dependency check.

No stage is complete merely because its documentation exists.
