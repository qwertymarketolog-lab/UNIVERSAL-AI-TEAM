# Data Model

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Design requirements

Persist task state and provenance independently of model context. Use stable IDs, versioned schemas, append-only events for material actions and explicit links between source revisions, attempts, workspaces and evidence.

## 2. Core entities

### Project
`project_id`, name, repository locator, default policy, data classification, owner and registry revision.

### Task
`task_id`, project, requester, objective, scope, non-goals, priority, state, acceptance criteria, risk class, budget reference, deadline and timestamps.

### Plan
`plan_id`, task, version, work packages, dependencies, path boundaries, verification plan, estimate, risks, approval status and author.

### Run / Job / Attempt
Run groups a task execution. Job is a role-specific unit. Attempt is one concrete invocation. Store model/runtime, contract version, input/context hashes, status, lease, resource use and timestamps.

### Workspace
Workspace identity, repository, base commit, branch/worktree, isolation mode, path policy, lease, status and artifact references.

### Approval
Approval ID, approver, exact action/resource, argument digest, scope, currency, max amount, usage mode, expiry, consumption and revocation.

### PolicyDecision
Principal, action, resource, decision, policy version, reason, constraints, approval reference and timestamp.

### ToolAction
Action ID, task/run/job/attempt, tool, normalized arguments digest, policy decision, start/end, result status and output artifact references.

### Finding
Stable finding ID, severity, category, location, impact, reproduction, evidence, closure criteria, status and reviewer.

### Evidence
Evidence ID, candidate revision/hash, check, environment, command, raw artifact URI/hash, parser/version, verdict, provenance and timestamps.

### DecisionRecord
Decision ID, proposal/accepted/rejected status, owner, rationale, scope, date and supersession link.

### UsageLedger
Provider/model, call/attempt, currency, estimated/reserved/actual amount, token counts, price source/time, approval and budget scopes.

## 3. Event journal

Append events for task creation, state transition, plan revision, approval, dispatch, tool action, workspace mutation, finding, verification, budget reservation/reconciliation, cancellation and acceptance. Events include actor, timestamp, correlation IDs and payload hash.

## 4. Data integrity

Use foreign keys or equivalent referential validation. Enforce unique idempotency keys. Schema migrations are versioned and reversible where safe. Raw evidence is immutable; derived summaries are reproducible and versioned. Sensitive values are excluded or encrypted under a separately approved key-management design.

## 5. Retention

Retention is policy-driven by data classification and project. Preserve audit evidence for the required period. Workspace cleanup must not remove evidence or unresolved task artifacts. Deletion requests must respect legal, security and owner approval requirements.

## 6. Suggested storage evolution

MVP may use a transactional relational database plus filesystem/object storage for artifacts. Do not introduce a distributed event platform until measured scale requires it. The logical event journal must remain append-only even if the first implementation uses database tables.
