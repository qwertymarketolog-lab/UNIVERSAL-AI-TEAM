# Orchestration and Task Lifecycle

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Task state machine

Primary states:

- `RECEIVED`
- `TRIAGE`
- `CONTEXT_READY`
- `PLANNING`
- `AWAITING_APPROVAL`
- `READY`
- `CODING`
- `REVIEWING`
- `TESTING`
- `SECURITY_CHECK`
- `REWORK_REQUIRED`
- `VERIFYING`
- `READY_FOR_ACCEPTANCE`
- `ACCEPTED`
- `CANCELLED`

Exceptional states: `BLOCKED_POLICY`, `BLOCKED_QUOTA`, `BLOCKED_PROVIDER`, `BLOCKED_DEPENDENCY`, `HOLD`, `FAILED`.

Only the Orchestrator may apply task state transitions, and every transition must have an event, actor, timestamp, reason and policy context. Agent-reported status is input to reconciliation, not direct authority over task state.

## 2. Transition rules

- RECEIVED → TRIAGE after request validation.
- TRIAGE → CONTEXT_READY after repository/project identity and mandatory context are resolved.
- CONTEXT_READY → PLANNING after baseline and scope inspection.
- PLANNING → AWAITING_APPROVAL when approval is required; otherwise READY.
- READY → CODING only after workspace and execution policy checks.
- CODING → REVIEWING after candidate artifact capture.
- REVIEWING → REWORK_REQUIRED on actionable findings; otherwise TESTING.
- TESTING → REWORK_REQUIRED on acceptance/regression failures; otherwise SECURITY_CHECK when required.
- SECURITY_CHECK → REWORK_REQUIRED on actionable security findings; otherwise VERIFYING.
- VERIFYING → READY_FOR_ACCEPTANCE only when all required gates have valid evidence.
- READY_FOR_ACCEPTANCE → ACCEPTED only by authorized acceptance action.
- Any active state may transition to a blocked/cancelled state under policy and recovery rules.

Rework returns to CODING with a new attempt and explicit finding references. Retry count and total budget are bounded.

## 3. Planning output

A plan contains:
- objective and non-goals;
- repository, base commit and worktree state;
- work packages and dependencies;
- write boundaries per worker;
- interfaces and integration points;
- acceptance criteria and verification commands;
- security/data risks;
- required approvals;
- resource estimate and hard limits;
- rollback/recovery plan;
- unresolved assumptions.

Parallel work is allowed only for non-overlapping write boundaries or explicitly coordinated shared interfaces. Integration is a separate task phase.

## 4. Scheduling and concurrency

Use bounded worker pools and per-project concurrency limits. A task lease prevents two orchestrators from owning the same active task. A workspace lease prevents concurrent mutation. Parallel jobs must have unique workspace IDs and explicit merge/integration strategy.

Priority is policy-controlled; owner-critical work may preempt queued work but must not silently kill active writes. Cancellation first stops new tool calls, then requests worker shutdown, then reconciles partial changes.

## 5. Retry and failover

Retry only transient errors and only when the operation is safe to repeat. Use idempotency keys. Do not retry policy denials, invalid requests or deterministic test failures without a change. On provider/model failover, preserve attempt history and verify that the new model meets task requirements and budget. Stop on quota exhaustion; mark `BLOCKED_QUOTA`.

## 6. Recovery

On restart:
1. Load durable task and job state.
2. Reconcile active leases and worker heartbeats.
3. Inspect workspace and Git state without mutation.
4. Match persisted action journal to actual artifacts.
5. Mark uncertain writes HOLD and require reconciliation.
6. Resume only from a safe checkpoint.

Never assume an interrupted command did nothing. Never replay a destructive or non-idempotent action blindly.

## 7. Completion

A task is ACCEPTED only when required checks are reproducible, findings are closed or explicitly accepted by the authorized owner, evidence is retained, and all release approvals are satisfied. Documentation-only completion must not be represented as implementation or deployment.
