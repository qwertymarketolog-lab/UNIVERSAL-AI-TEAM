# UNIVERSAL-AI-TEAM — Technical Architecture Blueprint

**Status:** Proposed target architecture  
**Related decision:** ADR-0012 — Architecture direction  
**Scope:** Architecture, contracts, security remediation plan, acceptance criteria  
**Implementation status:** Documentation only; no runtime changes authorized by this document

## 1. Executive decision

UNIVERSAL-AI-TEAM (UAT) remains the system of governance and policy ownership. External frameworks and executors are replaceable components behind UAT-owned contracts.

- Preserve the UAT core: governance, roles, levels, budgets, approvals, evidence, project registry and operator controls.
- Evaluate LangGraph as the preferred orchestration runtime through a mock-only proof of concept.
- Keep CrewAI as a competing orchestration candidate and compare it against the same workload and acceptance suite.
- Evaluate OpenHands as a specialized coding executor, not as the UAT control plane.
- Retain OpenCode as an existing executor behind the same execution boundary.
- Route every task through one UAT-controlled Control Plane and one policy-enforcing Host Adapter.
- Do not install, deploy, merge, migrate production state or invoke paid models as part of the architecture phase.

## 2. Architecture invariants

These are non-negotiable properties of the target system.

1. **UAT owns policy.** Frameworks and executors cannot grant themselves roles, permissions, budgets or project access.
2. **One ingress, one execution route.** Telegram, CLI, API and future interfaces submit task requests to the same Task Service. No interface may call an executor directly.
3. **Default deny.** Missing, malformed, stale or ambiguous authorization data blocks execution.
4. **Least privilege.** Each task receives only the project, paths, tools, network access and time/budget allowance explicitly approved for it.
5. **Enforcement is external to prompts.** System prompts and agent instructions are not security boundaries. Enforce access in the adapter, OS/container sandbox and credential boundary.
6. **Auditable transitions.** Every state change, approval, policy decision, executor invocation and result has a traceable event/evidence record.
7. **Idempotent control operations.** Retries, callbacks and duplicate submissions must not create duplicate side effects.
8. **Fail closed, preserve evidence.** On uncertainty or infrastructure failure, stop new side effects, preserve state and report the failure.
9. **Replaceable orchestration.** LangGraph/CrewAI are adapters behind UAT-owned interfaces; no framework-specific types leak into core domain contracts.
10. **Human approval for elevated or irreversible actions.** No implicit approval from a model response.

## 3. Target component model

### 3.1 Control plane

- **Ingress adapters:** Telegram, CLI, API. Authenticate the caller and normalize requests; do not invoke models or executors.
- **Task Service:** validates and creates a task, assigns a stable task ID, persists the initial state and emits an event.
- **Policy / Governance Engine:** resolves actor, role, level, project, action, allowed paths, tool permissions, budget and approval requirements.
- **Approval Service:** records explicit human decisions with actor, scope, timestamp, expiry and decision rationale.
- **Orchestration Port:** UAT-owned interface used by an orchestration adapter. LangGraph is the first PoC implementation; CrewAI is the comparison implementation.
- **Model Router:** selects only eligible models for the requested role and task under the active policy, availability and budget. No paid fallback without explicit approval.
- **Execution Gateway / Host Adapter:** the only path to executors. Revalidates authorization immediately before execution and constructs a constrained execution context.
- **Executor adapters:** OpenCode, OpenHands and future tools. They cannot bypass the gateway or access the task store/policy engine directly.
- **QA / Security reviewers:** independent checks over outputs and changes; review authority is distinct from implementation authority.
- **Evidence Service:** stores immutable or append-only records of decisions, inputs/outputs metadata, checks, artifacts and provenance.
- **Operational Task Store:** authoritative live task state for the single-node deployment. GitHub remains the governance/decision/evidence publication surface, not a competing live task database.

### 3.2 Conceptual flow

```text
Telegram / CLI / API
        |
        v
   Ingress Adapter
        |
        v
     Task Service ------> Operational Task Store
        |
        v
 Policy + Governance <---- Approval Service
        |
        v
 Orchestration Port <---- LangGraph adapter (PoC)
        |                 CrewAI adapter (comparison)
        v
    Model Router
        |
        v
 Execution Gateway / Host Adapter
        |
        +---- OpenCode adapter
        +---- OpenHands adapter
        +---- future executors
        |
        v
 QA / Security / Evidence
        |
        v
 Task result + audit trail
```

The diagram is logical, not a claim that all components already exist or are integrated.

## 4. Ownership boundaries

| Concern | UAT-owned authority | External component role |
|---|---|---|
| Roles, levels, permissions | Governance registry and policy engine | Consume scoped identity/context |
| Project identity and paths | Project registry | Work only in assigned workspace |
| Budget and model eligibility | Model Router + budget policy | Report usage and capability |
| Approval | Approval Service | Request approval; never self-approve |
| Task lifecycle | Task Service + operational store | Emit progress/results |
| Orchestration | Orchestration Port and adapter contract | Schedule graph/flow execution |
| File/process access | Host Adapter plus OS sandbox | Operate only within sandbox |
| QA/security decision | UAT review policy and independent reviewer | Supply artifacts and test evidence |
| Evidence | Evidence Service | Supply provenance and execution metadata |

## 5. Canonical contracts

Contracts are versioned, framework-neutral JSON-compatible domain objects. The examples below are illustrative minimum fields; implementation must add schema validation, strict enums, size limits and compatibility tests.

### 5.1 Task

Required fields:

- `schema_version`
- `task_id` — globally unique stable identifier
- `request_id` — idempotency key for ingress
- `actor_id`, `actor_type`
- `project_id` — canonical registry ID, normalized once at ingress
- `objective`
- `requested_role` and `requested_level`
- `status`
- `created_at`, `updated_at`
- `policy_decision_id`
- `budget_reservation_id`
- `approval_ids`
- `trace_id`

Task status is an explicit state machine, not a free-form string. Minimum states:

`RECEIVED → VALIDATING → AWAITING_APPROVAL → QUEUED → RUNNING → REVIEW → SUCCEEDED`

Terminal alternatives: `REJECTED`, `FAILED`, `CANCELLED`, `EXPIRED`.

A plan being generated is not task completion. Planning and execution must be represented as distinct stages/subtasks.

### 5.2 Approval

Required fields:

- `approval_id`, `task_id`, `requested_by`
- `scope` — exact action/resource/paths being approved
- `policy_version`
- `decision` — `APPROVED` or `REJECTED`
- `decided_by`, `decided_at`
- `expires_at`
- `reason`
- `consumed_at` / consumption state for one-time approvals

An approval is bound to the exact task, project, action and scope. It cannot be reused for a different method, endpoint, path set or task. Expired or mismatched approvals are invalid.

### 5.3 Evidence

Required fields:

- `evidence_id`, `task_id`, `trace_id`
- `kind` — policy decision, approval, executor event, test result, artifact, review or failure
- `producer`, `producer_version`
- `created_at`
- `content_digest` and artifact locator where applicable
- `correlation_id`
- `integrity_metadata`

Secrets, credentials and unnecessary personal data must never be copied into evidence. Evidence records should be append-only; corrections are new linked records, not silent rewrites.

### 5.4 ExecutionRequest

Required fields:

- `execution_id`, `task_id`, `attempt`
- `executor_type`, `executor_version`
- `project_id`, `workspace_id`
- `allowed_paths`, `denied_paths`
- `allowed_operations`, `allowed_tools`
- `network_policy`
- `resource_limits` (time, CPU/memory where enforceable, output size)
- `budget_reservation_id`
- `approval_ids`
- `policy_decision_id`
- `expires_at`, `trace_id`

The gateway derives this object from trusted policy state. A caller or agent cannot supply a broader permission set and have it accepted.

## 6. Host Adapter security remediation

The Host Adapter is a security boundary. Unit tests of helper functions are insufficient; acceptance must demonstrate enforcement in the actual execution path.

### H1. Eliminate bypass routes

- Inventory all executor invocation sites, including Telegram task submission, CLI, API, workers and retry/failover paths.
- Make the Execution Gateway the only module allowed to invoke an executor.
- Replace direct Telegram-to-OpenCode execution with Task Service submission.
- Add architecture tests/static checks that fail if ingress modules import or call executor clients directly.
- Verify all failover and cleanup paths use the same gateway and authorization context.

**Acceptance:** a test proves that every supported ingress reaches the gateway and no direct executor invocation is possible from an ingress adapter.

### H2. Enforce project and path authorization

- Resolve project IDs through one canonical registry; reject aliases that do not map unambiguously.
- Validate workspace root and every requested path after canonicalization.
- Defend against traversal, symlinks, hardlinks where relevant, path-prefix confusion, mount escapes and time-of-check/time-of-use races.
- Do not rely only on application-level `authorize_path()`; enforce the boundary with OS permissions and a dedicated workspace/container sandbox.
- Default to read-only or deny until the required write scope is explicitly granted.
- Keep project workspaces separate and prevent cross-project mounts.

**Acceptance:** adversarial tests attempt traversal, symlink escape, absolute-path escape, sibling-project access and unauthorized writes; all are denied at runtime, not merely by a helper.

### H3. Bind authentication to the request

- HMAC canonical payload must include HTTP method, normalized path, timestamp, nonce and body digest.
- Define canonicalization once and test method/path/body tampering.
- Enforce a narrow timestamp window and atomic nonce replay protection.
- Use constant-time signature comparison.
- Rotate keys and keep them outside source control; never log secret material.

**Acceptance:** changing method, path, body, timestamp or reusing a nonce invalidates the request.

### H4. Least-privilege service identity

- Replace root execution with a dedicated non-login service account where operationally feasible.
- Grant only required workspace, socket and state-store permissions.
- Remove unnecessary Linux capabilities; use systemd hardening and filesystem restrictions.
- Keep secrets in a protected secret store or root/service-readable credential file, not command arguments or logs.

**Acceptance:** service runs as the dedicated identity and tests demonstrate it cannot read unrelated project or system files.

### H5. Tool, process and network controls

- Explicitly allowlist tools and commands per task class.
- Apply process timeout, output limits, resource controls and process-tree cleanup.
- Deny network by default; allow only declared destinations when a task requires network.
- Ensure cancellation terminates the complete process tree and records the outcome.
- Do not treat prompt text such as PLAN_ONLY as an enforcement mechanism.

**Acceptance:** unauthorized tool/network/process attempts are blocked by the runtime boundary and recorded.

### H6. Fail-closed behavior

- Missing registry entry, empty/invalid allowed paths, expired approval, unknown role, invalid budget reservation or unavailable policy engine blocks execution.
- Adapter errors must not be swallowed or converted into success.
- Cleanup/abort errors must not mask the original execution error.
- No automatic paid-model fallback.

**Acceptance:** fault-injection tests cover policy service outage, malformed context, expired approval, missing project, timeout, cancellation and cleanup failure.

## 7. Dispatcher and task lifecycle remediation

1. Define one task state machine and enforce legal transitions transactionally.
2. Use a durable queue/worker boundary so Telegram polling is not blocked by long-running execution.
3. Make task submission idempotent using `request_id`.
4. Route all model selection through one canonical Model Router and canonical role registry.
5. Select retry candidates only from the requested role's eligible models.
6. Bound attempts, backoff, total elapsed time and budget consumption.
7. Classify retryable errors by typed error codes; do not retry generic server errors based only on message text.
8. Make cancellation and abort idempotent; do not abort the same session through competing cleanup paths.
9. Persist each attempt, executor session, result and failure before advancing state.
10. Distinguish planning, execution, QA and final completion in task status.
11. Preserve successful prior results when a later agent fails; never silently discard partial evidence.
12. Apply the same authorization and gateway path to lead synthesis and all secondary agents.

**Acceptance:** deterministic tests cover success, partial success, retry exhaustion, non-retryable errors, timeout, cancellation, duplicate requests, worker restart and state recovery.

## 8. Model routing and budget policy

- One canonical role registry is the source of truth for role IDs, levels, capabilities and model eligibility.
- Configuration files are validated against the canonical schema in CI.
- A model is eligible only when its provider/model identity, availability, pricing/free status and capability metadata are verified under current policy.
- Reserve budget before execution; reconcile actual usage afterward.
- Paid execution requires explicit approval bound to the task and estimate.
- Auto-paid fallback remains disabled.
- Unknown pricing, unknown model identity or stale verification results cause rejection or an explicitly approved manual decision.

**Acceptance:** tests prove no route can bypass role eligibility, budget reservation or paid-model approval.

## 9. Data and persistence boundaries

- The operational task store is the single source of truth for live task status on the initial single-node deployment.
- Use transactions for state transitions, idempotency records and approval consumption.
- Store event history sufficient to reconstruct task state.
- GitHub stores reviewed architecture decisions, implementation plans, code review and selected evidence summaries.
- Do not mirror mutable live task state into GitHub as a second authority.
- Define backup, restore and schema migration procedures before production schema changes.
- Never place secrets or raw credentials in task prompts, task records, evidence or GitHub.

## 10. Orchestration and executor evaluation

### LangGraph vs CrewAI

Run the same mock-only scenarios through both adapters. Do not compare unrelated demos.

Required scenarios:
- sequential multi-role task with approval gate;
- parallel work with deterministic aggregation;
- worker failure and bounded retry;
- pause/resume after human approval;
- process restart and state recovery;
- cancellation during execution;
- budget exhaustion and policy denial;
- partial result preservation and evidence generation.

Score each on:
- correctness of state transitions;
- recoverability and durability;
- policy enforcement integration;
- deterministic testing and observability;
- concurrency behavior;
- operational complexity;
- dependency footprint and maintainability.

UAT-owned contracts and policy tests must remain identical for both candidates. Framework convenience cannot compensate for a policy bypass.

### OpenHands as executor

Evaluate separately behind the same Execution Gateway:
- workspace isolation and cleanup;
- command/tool permission enforcement;
- ability to operate without broad host privileges;
- artifact and patch provenance;
- timeout/cancellation behavior;
- compatibility with independent QA and evidence capture.

OpenHands is not allowed to own UAT identity, project authorization, budget, approvals or task truth.

### Decision gate

Select a framework only after the same acceptance suite passes and the results are reviewed. If neither candidate meets the invariants, retain the UAT orchestration port and defer adoption.

## 11. Delivery sequence and gates

| Phase | Deliverable | Gate |
|---|---|---|
| 0. Baseline | Read-only module map, invocation map, current branch/commit and test inventory | Findings tied to exact commit; no secrets read |
| 1. Contracts | Versioned Task, Approval, Evidence and ExecutionRequest schemas; state machine | Schema, compatibility and transition tests pass |
| 2. Security design | Threat model, permission matrix, sandbox design and adapter API | Independent security review approves design |
| 3. Host Adapter | Gateway-only invocation, runtime path isolation, HMAC/replay controls, least privilege | Adversarial runtime tests pass |
| 4. Dispatcher | Unified routing, bounded failover, durable worker and cancellation | Fault-injection and recovery tests pass |
| 5. Mock PoC | LangGraph/CrewAI comparison and OpenHands executor evaluation | Same workload and acceptance suite reviewed |
| 6. Controlled integration | Separate implementation branch, staged rollout and rollback plan | Explicit operator approval for each deployment step |

No phase automatically authorizes the next. A gate failure returns the work to remediation.

## 12. Required test matrix

| Area | Minimum proof |
|---|---|
| Ingress | Telegram/CLI/API cannot invoke executors directly |
| Identity | Unauthorized actor and unknown role are rejected |
| Project | Invalid or ambiguous project ID is rejected |
| Paths | Traversal, symlink and cross-project access denied at runtime |
| HMAC | Method/path/body tampering and nonce replay rejected |
| Approval | Wrong-scope, expired and reused approval rejected |
| Budget | Insufficient budget blocks execution; paid fallback remains off |
| Routing | Only role-eligible models are selected |
| Failover | Bounded attempts; only typed retryable failures retried |
| Cancellation | Process tree stopped; state and evidence persisted |
| Recovery | Restart resumes from durable state without duplicate side effects |
| Evidence | State transitions and artifacts have traceable provenance |
| Privilege | Service identity cannot access unrelated host resources |

## 13. Operational rules for this work

Until a separate implementation authorization is given:

- Documentation and read-only inspection only.
- No package installation or framework adoption.
- No real model or agent invocation.
- No paid provider calls and no auto-paid fallback.
- No edits to live Kali paths, deployed services, Telegram runtime or production configuration.
- No merges to `main`, no production migrations and no service restarts.
- No secrets, API keys or `.env` contents may be read or committed.
- Implementation changes, even on a feature branch, require a scoped change plan and explicit approval of the implementation phase.

## 14. Immediate next actions

1. Build a read-only inventory of every executor invocation and ingress route against a pinned repository commit.
2. Map current Host Adapter functions to the security requirements H1–H6; mark each as implemented, partial, absent or unverified.
3. Draft the canonical schemas and state-transition table without changing runtime code.
4. Prepare adversarial tests for the actual sandbox boundary before implementing enforcement.
5. Return with a short gap matrix, proposed file-level change plan, rollback strategy and exact tests for approval.

**Definition of done for the foundation:** every task has a durable identity and lifecycle; every executor invocation passes through a policy-enforcing gateway; project and path access is constrained outside the model prompt; approvals and budget are checked at execution time; and failures are recoverable and auditable.
