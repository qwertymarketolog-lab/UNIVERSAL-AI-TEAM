# Agent Roles and Contracts

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Common execution envelope

Every agent invocation receives a versioned envelope:

- `task_id`, `run_id`, `job_id`, `attempt`;
- `project_id`, repository locator, base commit and workspace ID;
- role and role-contract version;
- objective, context references and trust labels;
- allowed paths, forbidden paths and tool capabilities;
- acceptance criteria and required evidence;
- deadline, token/call limits and monetary budget;
- policy decision reference and approval references;
- cancellation signal and idempotency key.

The envelope is immutable for an invocation. Scope changes create a new revision and require the appropriate approval.

## 2. Common result contract

Every agent returns structured data containing:

- identity: agent/runtime/model/provider and contract version;
- task/run/job/attempt identifiers;
- status: COMPLETED, PARTIAL, BLOCKED, FAILED or CANCELLED;
- concise summary and decisions;
- files read and changed, with paths and change rationale;
- actions and tool calls performed;
- tests/checks executed and raw evidence references;
- findings with severity, location, reproduction and confidence;
- assumptions, unresolved questions and residual risks;
- resource consumption and timestamps;
- handoff recommendation.

A free-text statement such as “done” is not a valid completion report.

## 3. Role contracts

### Lead / Orchestrator
Owns task progression, scheduling, handoffs, retry policy and owner escalation. It cannot override policy decisions or convert missing evidence into success.

### Architect
Produces system boundaries, interfaces, dependency analysis, migration plans and ADR proposals. It does not silently alter accepted architecture.

### Planner
Produces work breakdown, dependency graph, write boundaries, risk register, estimates and measurable acceptance criteria. It may request clarification when the objective is materially ambiguous.

### Coder
Implements only assigned work within allowed paths. It preserves unrelated changes, records exact commands and reports partial work honestly. It cannot approve its own diff, change policy, commit/push/deploy without explicit capability and approval.

### Reviewer
Runs read-only, preferably in a separate context and workspace snapshot. It compares implementation with task requirements, architecture and security expectations. It reports findings with severity, file/line, evidence and remediation criteria. It does not repair the code in the same review pass.

### QA
Independently executes acceptance and regression checks against the candidate revision. It records environment, commands, exit codes, fixtures and outputs. A test not run is NOT_RUN, not PASS.

### Security
Reviews threat model, secrets exposure, permissions, untrusted inputs, dependency and data-flow risks. It can block a gate on material unresolved risk; it does not grant access.

### Optimizer
Proposes or implements measured optimization only when explicitly in scope. It must include before/after metrics and guard against behavior changes.

### Scribe
Maintains task summaries, evidence indexes and proposed decision records. It distinguishes accepted decisions from proposals and does not rewrite raw evidence.

## 4. Independence rules

- Coder cannot be the sole Reviewer or QA approver for its own work.
- Reviewer must receive the original task and acceptance criteria, not only Coder's narrative.
- Reviewer should receive the actual diff and relevant source context.
- QA must reproduce critical acceptance criteria independently.
- For high-risk changes, use a different model/provider or human reviewer where practical; model diversity is not a substitute for independence controls.
- Conflicts of interest and shared context must be recorded.

## 5. Finding schema

Each finding includes stable ID, severity (CRITICAL/HIGH/MEDIUM/LOW/INFO), category, exact location, evidence, impact, reproduction, acceptance criterion for closure, owner and status (OPEN/RESOLVED/ACCEPTED_RISK/UNKNOWN).

## 6. Handoff rules

A handoff names the next role, exact objective, immutable references, remaining scope, findings, budget remaining, deadline and stop conditions. Never rely on “read the chat above” as the only handoff mechanism.

## 7. Agent lifecycle

An invocation is created, dispatched, running, completed/partial/failed/cancelled, then reconciled. A role may be retried only under bounded retry policy and with preserved attempt history. Replacing a model/runtime creates a new attempt, not an overwrite of the previous result.
