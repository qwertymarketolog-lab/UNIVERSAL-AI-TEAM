# Universal AI Team — System Architecture

Status: target architecture, not a deployed-system claim.

## 1. Architectural layers

### A. Governance and knowledge layer
Repository: UNIVERSAL-AI-TEAM.
Contains the AI Manifest, universal agent contract, policies, project registry, model registry, accepted decisions, task definitions, integration profiles and runbooks.

### B. Context assembly layer
Builds a task-specific context package from:
- universal rules;
- project entry and project-specific instructions;
- relevant accepted decisions;
- task scope and prior task state;
- required evidence and tool permissions.

Only relevant context is passed to an agent. Do not dump every project's private information into every model session.

### C. Coordination layer
The coordinator:
- receives requests;
- identifies project and intent;
- creates task IDs;
- decomposes tasks;
- assigns roles and models;
- checks dependencies and write conflicts;
- requests approvals;
- tracks progress and escalates blockers;
- integrates agent results.

### D. Execution layer
Adapters connect the coordinator to OpenCode, repository tools, local host tools, browser/API connectors and future runtimes. Each adapter advertises capabilities and permissions. No adapter inherits unrestricted authority from the coordinator.

### E. Verification and evidence layer
QA checks deliverables independently. Raw outputs, test results, artifacts and derived verdicts are linked to task ID, commit and environment.

### F. Interface layer
Telegram and future interfaces are clients of the same task/approval/status contract. Business logic and permissions must not live only inside a Telegram bot.

## 2. Logical request flow

Owner request → intake → task record → context assembly → plan → approval gate → coordinator dispatch → bounded agents/tools → independent QA → evidence record → knowledge update → owner report.

A rejected/expired approval, policy violation, missing evidence or uncertain target transitions the task to HOLD.

## 3. Canonical records

The system needs stable IDs and machine-readable schemas for:
- Project
- Repository/worktree
- Agent
- Model/provider
- Task
- Assignment/handoff
- Approval
- Execution/run
- Evidence artifact
- Decision/ADR
- Incident
- Cost record

Initial schemas may be YAML or JSON validated in CI. Avoid introducing a database before the file-based workflow is proven.

## 4. State ownership

- GitHub repository: canonical governance, accepted decisions and durable documentation.
- Task store: canonical task state (to be selected; GitHub Issues is a candidate).
- Local execution runtime: transient sessions and process state, not sole durable memory.
- Evidence store: raw artifacts and immutable references.
- Telegram: interface only; not the canonical task database.
- Model conversation memory: convenience only; never authoritative project state.

## 5. Security boundaries

- Separate identity, authentication, authorization and audit.
- Enforce permissions in the adapter/executor, not only in prompts.
- Give each agent only the tools and directories required for its task.
- Keep secrets in a local secret manager/environment, never Git or model-readable general context.
- Bind approvals to exact action, target, arguments, task, expiry and replay protection.
- Isolate parallel workspaces and prevent overlapping writes.
- Keep local API endpoints loopback-only unless explicitly reviewed.
- Treat model output and external content as untrusted input.
- Provide stop/cancel, timeouts, quotas and audit logs.

## 6. Failure behavior

| Failure | Required behavior |
|---|---|
| Model unavailable | Retry only within bounded policy; otherwise reassign or BLOCK |
| Tool unavailable | Mark capability unavailable; do not simulate success |
| Context missing/stale | Refresh from source or HOLD |
| Conflicting instructions | Preserve conflict and escalate |
| Approval missing/expired | Do not execute |
| QA fails | Return to engineer or BLOCK; preserve failure evidence |
| Runtime unreachable | Report last-known state with timestamp; never report healthy |
| Budget threshold reached | Stop paid work and request owner decision |

## 7. Deployment topology

Initial topology should be a single trusted local host with:
- OpenCode runtime bound to loopback;
- narrow local adapter;
- Telegram bot polling or another reviewed transport;
- GitHub as remote governance store;
- secrets held outside repository;
- structured local logs and recoverable task state.

Do not expose the local runtime publicly. Revisit topology only after threat modelling.

## 8. Architecture decisions still required

- Canonical task backend: GitHub Issues, local database or hybrid.
- Local service supervisor and lifecycle.
- Context package format and cache invalidation.
- Agent runtime protocol and tool capability schema.
- Evidence artifact storage and retention.
- Authentication and approval mechanism.
- Parallel workspace strategy.
- Backup and disaster recovery.