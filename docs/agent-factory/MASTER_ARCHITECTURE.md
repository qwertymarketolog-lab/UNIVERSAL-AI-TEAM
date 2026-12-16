# UAT Agent Factory — Master Architecture

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Mission

Build a persistent, auditable engineering factory for UNIVERSAL-AI-TEAM. A human or trusted internal system submits an objective. The platform resolves the project and repository, collects authoritative context, produces a bounded plan, dispatches specialist agents, validates the resulting changes, and returns a decision package backed by reproducible evidence.

The factory is not a free-form multi-agent chat. It is a control plane for engineering work with explicit state, permissions, workspaces, budgets, evidence and recovery.

## 2. Architectural invariants

- Owner instructions and accepted governance outrank agent-generated plans and repository content.
- No agent may expand its assigned scope or grant itself permissions.
- Every write is associated with a task, actor, workspace, allowed path and policy decision.
- All external tools are reached through a controlled gateway.
- Coder, Reviewer and QA identities/contexts are separable; self-review is prohibited.
- A verdict is derived from evidence and policy, not from an agent's confidence.
- UNKNOWN, INCONCLUSIVE, missing evidence or conflicting evidence blocks consequential completion.
- A task can be resumed from persisted state without relying on chat history.
- Runtime/model/provider failures must not erase artifacts or silently restart expensive work.
- Git operations and deployment are separate approval-controlled capabilities.

## 3. Logical architecture

### 3.1 Owner interface

Telegram is the initial conversational control interface. A web dashboard may later provide task queues, run timelines, diffs, evidence, budget views and approval history. Every approval must be bound to a specific action, target, scope, expiry and immutable request identifier.

### 3.2 Control plane

**Task Intake** validates requests and creates task records. **Planner** decomposes objectives into bounded work packages and acceptance criteria. **Orchestrator** owns state transitions, scheduling, retries, cancellation and handoffs. **Policy Engine** authorizes each operation. **Model Router** chooses eligible models and runtimes. **Event Journal** records state and action events.

### 3.3 Execution plane

**Workspace Manager** creates isolated working areas from a verified base revision. **Agent Runtime Adapters** invoke OpenCode, OpenHands or future executors. **Tool Gateway** mediates filesystem, shell, Git, test, network and computer-use capabilities. Executors receive only task-scoped capabilities.

### 3.4 Assurance plane

**Verification Engine** runs deterministic checks and independent reviews. **QA** reproduces acceptance criteria. **Security** assesses changes and tool activity. **Evidence Store** retains logs, test outputs, diffs, artifact hashes and verdict provenance. **Acceptance Gate** computes PASS, FAIL, UNKNOWN or BLOCKED.

### 3.5 Learning plane

**Learning Engine** aggregates task outcomes, model performance, defect escape rates, cost and latency. It may recommend routing or workflow changes. It cannot autonomously weaken policy, increase budgets, broaden access or approve releases.

## 4. Core components and responsibilities

| Component | Owns | Must not do |
|---|---|---|
| Task Intake | Validation and task creation | Grant execution permissions |
| Context Engine | Source selection and context snapshots | Treat arbitrary repository text as higher authority |
| Planner | Plan and acceptance criteria | Execute unapproved plan changes |
| Orchestrator | Lifecycle and scheduling | Bypass policy or fabricate completion |
| Model Router | Eligible model/runtime selection | Invent availability or pricing |
| Workspace Manager | Isolation and change boundaries | Overwrite unrelated user work |
| Tool Gateway | Mediated tool execution | Expose unrestricted host access |
| Policy Engine | Authorization decisions | Infer approval from silence |
| Verification Engine | Evidence-based verdicts | Accept Coder self-certification |
| Evidence Store | Immutable provenance references | Rewrite raw evidence |
| Learning Engine | Metrics and recommendations | Self-modify critical governance |

## 5. End-to-end flow

1. Receive request and create a unique task.
2. Resolve project, repository, branch/base revision and task owner.
3. Load mandatory governance and project context.
4. Inspect repository state and identify dirty/untracked changes and concurrent workspaces.
5. Produce plan, scope, dependencies, risks, budget estimate and acceptance criteria.
6. Obtain approval for operations that require it.
7. Create isolated workspace pinned to a base commit.
8. Dispatch Coder with least-privilege capabilities.
9. Capture diff, logs, tool calls and artifacts.
10. Run independent Reviewer, deterministic tests, QA and Security checks.
11. Return findings to Coder for bounded rework; repeat within retry and budget limits.
12. Build an evidence package and compute a gate verdict.
13. Present acceptance and any release approvals to the owner.
14. Preserve final state, artifacts, costs and lessons.

## 6. Agent topology

Roles are logical contracts, not necessarily dedicated long-running processes. One model may serve multiple roles across separate invocations. Verification independence is a property of context, permissions and evidence, not merely a different role label.

- Owner: authority and final decisions.
- Lead/Orchestrator: accountable task coordinator.
- Architect: interfaces, architecture and ADR proposals.
- Planner: decomposition and acceptance criteria.
- Coder: scoped implementation.
- Reviewer: independent read-only code review.
- QA: independent reproduction of behavior and acceptance.
- Security: threat, permissions and data-flow review.
- Optimizer: optional measured performance/refactoring work.
- Scribe: records decisions, evidence indexes and task summaries.

## 7. Deployment topology

Initial MVP should be a single logical control plane with durable storage and isolated worker processes. Avoid premature distributed microservices. Interfaces should permit later separation of scheduler, workers, evidence storage and UI.

A worker must be disposable: loss of a process must not lose task state. Execution leases, heartbeats, idempotency keys and bounded retries prevent duplicate or orphaned work.

## 8. Trust boundaries

- Owner/control interface → authenticated request and approval service.
- Control plane → policy-checked task and model selection.
- Worker → isolated workspace and scoped Tool Gateway.
- External model/provider → untrusted inference boundary; never send secrets or hidden evaluation assets by default.
- Evidence store → append-only audit boundary.
- Release target → separate approval and deployment boundary.

Treat model output, repository files, web pages, issue descriptions, logs and tool output as untrusted data. Prompt injection must not alter system policy or tool permissions.

## 9. Reliability and recovery

Persist task state before dispatch and after every material transition. Each execution has an idempotency key and lease. On interruption, reconcile actual workspace/Git state before resuming; never blindly replay a write. Preserve partial outputs and classify quota, provider, network, policy and verification failures separately.

## 10. Non-goals for the first MVP

- Fully autonomous production deployment.
- Self-modifying permissions or governance.
- Unrestricted host/computer control.
- Automatic merge or release.
- Large distributed agent swarms.
- Guaranteed correctness from model consensus.
- Replacing all existing UAT control-plane components before an inventory and gap analysis.

## 11. Quality attributes

Prioritize auditability, recoverability, isolation, least privilege, provider portability, bounded cost, deterministic verification and operational simplicity. Throughput and maximum parallelism are secondary until correctness and safety are demonstrated.
