# UNIVERSAL-AI-TEAM — Project Context

**Purpose:** durable handoff context for any AI agent or human continuing work on this repository.  
**Language:** Russian is the working language for project operations and reports.  
**Last context update:** 2026-12-16.  
**Current mission gate:** `IMPLEMENTATION_HOLD` after read-only Mission H1 Stage A.  
**This document is a context index, not authorization to implement.**

## 1. Product mission

UNIVERSAL-AI-TEAM (UAT) is intended to become a governed, auditable AI team. An owner submits an objective; UAT validates the request and project, selects eligible roles/models, orchestrates specialist work, obtains explicit approvals where required, runs independent QA/Security review, preserves evidence, and reports the result.

UAT itself owns governance and policy. Interfaces, orchestration frameworks, models and coding executors are replaceable components; none may grant themselves permissions or bypass UAT policy.

## 2. Accepted architecture direction

The accepted strategic decision is **ADR-0012**:

1. Preserve the existing UAT Core; do not replace the core with an external framework.
2. Evaluate **LangGraph** as the preferred orchestration candidate through an isolated proof of concept.
3. Keep **CrewAI** as a competing candidate for a like-for-like comparison.
4. Evaluate **OpenHands** as a specialized, replaceable coding executor, not as the control plane.
5. Retain **OpenCode** as the current executor behind a single UAT-controlled execution boundary.
6. Fix Host Adapter security and the unified execution route before adopting a new orchestrator/executor.

UAT Governance owns roles, permissions, budgets, approvals and project policy. Telegram is an owner interface, not an executor. GitHub stores versioned decisions and durable documentation/evidence; it is not a competing live task database. Model routing must fail closed: unknown price, unverified free status or unavailable model means HOLD. Paid fallback is not permitted without explicit owner approval.

## 3. Target logical architecture

```text
Telegram / CLI / API
        |
        v
Ingress adapters (authentication + normalization; no executor calls)
        |
        v
UAT Task Service + operational Task Store
        |
        +---- Policy / Governance + Project Registry
        +---- Approval Service (durable, task/scope-bound)
        +---- Model Router (role, eligibility, budget, availability)
        |
        v
UAT Orchestration Port
        |---- LangGraph adapter (preferred PoC)
        |---- CrewAI adapter (comparison PoC)
        |
        v
Host Adapter / Execution Gateway (single policy-enforcing ingress)
        |
        +---- OpenCode executor adapter (current)
        +---- OpenHands executor adapter (evaluation)
        |
        v
Independent QA / Security / Evidence
        |
        v
Task result + audit trail + owner report
```

This is the target design, not a claim that all components are implemented or integrated today.

### Non-negotiable invariants

- UAT owns policy, project identity, task lifecycle, approval and evidence.
- One task ingress and one controlled executor route; interfaces cannot call executors directly.
- Default deny and least privilege. Missing, malformed, stale or ambiguous authorization blocks execution.
- Project root is resolved from the trusted registry, never accepted as caller authority.
- Prompts are not security boundaries. Enforcement must exist in the adapter/runtime and OS/container isolation.
- Approval is explicit, durable, time-limited, one-time and bound to the exact task/request/scope.
- Retries and duplicate submissions are idempotent; failures preserve evidence and stop new side effects.
- Orchestration frameworks remain behind UAT-owned contracts.
- Independent QA/Security authority is separate from implementation authority.
- A result without required evidence cannot be marked successful.

## 4. Durable architecture references

These documents are on their own GitHub branches; do not assume they are merged into every branch.

- [ADR-0012 — architecture direction](https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/blob/docs/adr-architecture-direction-20261216/decisions/ADR-0012-architecture-direction.md)
- [Architecture Blueprint — Host Adapter](https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/blob/docs/architecture-blueprint-host-adapter-20261216/docs/ARCHITECTURE_BLUEPRINT_HOST_ADAPTER.md)
- [Read-only Host Adapter Inventory](https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/blob/audit/read-only-host-adapter-inventory-20261216/docs/READ_ONLY_HOST_ADAPTER_INVENTORY.md)
- [Mission H1 Stage A report](tasks/MISSION_H1_STAGE_A.md)

ADR-0012 explicitly sets strategic direction and does **not** authorize implementation. The Blueprint is proposed target architecture and likewise does not authorize runtime changes.

## 5. Repository snapshot and provenance

The Mission H1 Stage A agent reported the following inspection boundary:

- Repository: `/root/UNIVERSAL-AI-TEAM`
- Branch: `feat/telegram-team-controls`
- HEAD: `64895ace055e28e7de4f535ac2fbbf57945ccae9`
- Stage A classification: read-only analysis; no files changed; no staging/commit/push/checkout; no tests run.
- Agent reported that tracked changes were absent and listed pre-existing untracked files/directories, including dispatcher/model-selection/Telegram bridge source and tests, audit-orchestrator, workflows and `__pycache__` directories.

**Important provenance limitation:** this is the agent's reported snapshot at Stage A time, not a live statement of the current Kali working tree. Earlier operator context also recorded staged and untracked work plus a verified recovery backup at `/root/UAT-RECOVERY-20261216`. Do not reconcile these differing snapshots by modifying the worktree. Before any implementation, inspect current `git status --short`, HEAD, branch and diffs read-only; preserve all staged, unstaged and untracked content. Do not infer that GitHub's branch state equals the local Kali state.

A separate documentation branch was created for this handoff:
`docs/project-context-mission-h1-20261216`, based on the reported HEAD above. This avoids modifying the existing working branch. The documentation branch commits only the two context documents; it does not contain or represent local uncommitted Kali work.

## 6. Mission H1 — Stage A findings

Stage A is **READ_ONLY_ANALYSIS_COMPLETE / IMPLEMENTATION_HOLD**. The full report, route map R1–R8, findings H1-F1–H1-F10, target contracts, proposed file list, test matrix T01–T18 and QA plan are in [tasks/MISSION_H1_STAGE_A.md](tasks/MISSION_H1_STAGE_A.md).

Most important source findings:

- **Critical:** Telegram `_submit_task()` directly creates OpenCode sessions and sends messages; it bypasses Host Adapter, registry checks and a durable approval flow.
- **High:** TelegramDispatchBridge can call Dispatcher directly; Dispatcher itself is a direct OpenCode API client.
- **High:** project/path permission helpers are not consistently applied on the real adapter execution path; computed permission rules are unused in the reported path.
- **High:** Task, Approval, ExecutionRequest and Evidence do not yet form one canonical lifecycle.
- **High:** Dispatcher failover helper is not wired into the main dispatch path; invocation-time model/agent revalidation is missing.
- **Medium:** Telegram has a project identifier mismatch/hardcoded value; read-only diagnostics and smoke/CI paths also contact OpenCode directly.
- **Unverified:** whether OpenCode 1.19.6 enforces the required path-level permission map at runtime.

These are source-inspection findings. They are not proof of live deployment state or real runtime isolation.

## 7. Planned implementation sequence — not yet authorized

The proposed work is divided into small, separately approved stages:

### B1 — Contracts and UAT Task Service
Proposed scope: `integrations/shared/execution_contracts.py`, `integrations/telegram-bot/uat_task_service.py`, minimal additive changes to `integrations/telegram-bot/task_store.py`, and corresponding tests.

Deliver: strict Task/Approval/ExecutionRequest/Evidence validation, canonical request hashing, expiry and one-time approval consumption, idempotency and safe recovery. No mutation execution.

### B2 — Host Adapter / unified ingress
Only after B1 review and separate authorization. Add authenticated PLAN/EXECUTE endpoints, validate contracts and project policy, enforce fail-closed behavior, and invoke the internal dispatcher only after all checks. Runtime permission enforcement remains a blocker until proven.

### B3 — Dispatcher as internal executor
Only after separate authorization. Remove alternate public execution paths, require adapter-authorized context, revalidate model/agent eligibility at invocation, and ensure retry/failover/cancel/cleanup use the same policy context.

### B4 — Telegram migration
Only after separate authorization. Telegram task submission, panel and diagnostics must use UAT Task Service / Host Adapter or be disabled until safe read-only adapter endpoints exist. Remove direct OpenCode task execution and direct Dispatcher access.

After each stage: independent read-only Security review, then separately authorized tests/QA. Do not combine all stages into one large agent task.

## 8. Current and continuing safety boundaries

Unless the owner explicitly changes them in a separate instruction:

- Do not rewrite or replace UAT Core.
- Do not enable mutation operations; current registry policy is read-only/default-deny and reported project registration is unverified.
- Do not use paid models, paid fallback or paid APIs.
- Do not read `.env`, credentials, tokens, private keys or secret values.
- Do not deploy, install dependencies, restart services or change the live Telegram service.
- Do not touch `/opt/universal-ai-team` or production runtime configuration.
- Do not use `--auto` or grant broad shell permissions.
- Do not run real OpenCode sessions, live Telegram, external agents or production tasks without separate explicit approval.
- Do not run `git reset`, `git clean`, `checkout`, `switch`, merge, commit or push unless separately authorized.
- Never overwrite or delete existing staged, unstaged or untracked work.
- Do not alter model-routing/budget policy as part of H1 without a separate decision.
- If implementation requires files outside the approved list, registry schema changes, service configuration or broader permissions: stop and request approval.

## 9. Independent verification rules

**Security Engineer (read-only):**
- Inspect exact diff and verify only approved files changed.
- Trace the real execution path, not just helper definitions.
- Confirm registry/project/path authorization and approval occur before any OpenCode session/message call.
- Confirm no caller-controlled absolute project directory.
- Confirm fail-closed behavior, replay/idempotency and safe error/audit serialization.
- Check that prompts are not treated as enforcement and that runtime/OS isolation claims are not overstated.

**QA Engineer (only after explicit test permission):**
- Run only the approved unit/mock test commands; no live services, paid models, external network calls or dependency installs.
- Preserve raw test output and record exact commands/results.
- Run `git diff --check`, inspect full diff and `git status --short`.
- Verify no accidental staging, generated files or changes outside scope.
- Separate unit/mock evidence from runtime evidence.

Runtime claims require a separately approved test plan and actual OpenCode 1.19.6 evidence. Unit tests and mocks cannot prove real file-read isolation, network denial, service-account isolation or production Telegram routing.

## 10. Handoff instructions for the next AI agent

1. Read this file and [tasks/MISSION_H1_STAGE_A.md](tasks/MISSION_H1_STAGE_A.md) completely.
2. Read ADR-0012, the Architecture Blueprint and Read-only Inventory linked above.
3. Treat all source findings as Stage A evidence, not as permission to edit.
4. Confirm the active repository, branch, HEAD and current worktree state read-only. Never assume the snapshot in this document is still current.
5. Preserve the owner's local backup and all existing staged/unstaged/untracked files.
6. Current gate is **IMPLEMENTATION_HOLD**. Do not start B1, B2, B3 or B4 until the owner explicitly authorizes the exact stage, file list and allowed commands.
7. If B1 is authorized, implement only B1, stop, and request independent review. Do not continue automatically to B2.
8. Report facts with labels **VERIFIED**, **INFERRED / PROPOSED**, and **UNVERIFIED / UNKNOWN**. Never claim a test or runtime check was performed unless there is fresh output proving it.

**Current next action:** owner review of Stage A and explicit authorization for B1. No implementation is authorized by this context document.

## 11. Model selection by role and safe handoff

The owner currently selects models directly in OpenCode for the **Lead**, **Coder** and **Reviewer** roles. This is an operator-controlled model choice, not yet proof that UAT's own Model Router or persistent role configuration is implemented.

### Role/model separation

- **Lead** coordinates work, maintains the mission plan, delegates bounded tasks and makes gate recommendations. Lead does not gain additional execution permissions merely by using a stronger model.
- **Coder** implements only the explicitly approved scope and reports exact files, diffs, commands and results. Coder cannot approve its own changes or declare its own work independently verified.
- **Reviewer** independently inspects the implementation and evidence. Reviewer is read-only unless a separate repair task is explicitly authorized. Reviewer should preferably use a different model family from Coder for high-risk work; this is a diversity heuristic, not a guarantee of correctness or independence.
- **QA** runs only explicitly authorized tests and distinguishes unit/mock results from integration/runtime evidence. QA does not grant execution permission.

### Model changes must not change task authority

- The selected model/provider may change between steps or during a task, but the task ID, objective, approved scope, acceptance criteria, policy constraints and approval state remain authoritative.
- Changing a model must never create, broaden, renew or bypass an approval; grant filesystem/network/tool permissions; change the project identity; or authorize a new operation.
- A model's claims, confidence or self-reported role are not authorization evidence. Permissions are enforced by UAT policy and trusted execution boundaries, not by prompts or model identity.
- A replacement model must receive a controlled handoff containing the current task state, relevant decisions, approved scope, acceptance criteria, artifacts/diffs, test evidence, unresolved findings and explicit prohibitions. Do not assume OpenCode automatically transfers all context when the model or session changes.
- Durable task state and evidence must live outside the model's transient context. A model switch must not erase or silently rewrite prior decisions, approvals, results or audit history.
- Record the actual provider/model identifier and, where available, model version for each role invocation so results can be traced and compared. Do not record credentials or secret values.
- If a replacement model is unavailable, unverified, over budget or requires a paid fallback, fail closed and request owner direction; do not silently substitute a paid model.

### Operational workflow

1. Lead defines the task and bounded acceptance criteria.
2. Owner authorizes the exact task scope where required.
3. Coder implements within that scope and produces a change/evidence summary.
4. QA runs the approved test set and records raw outcomes.
5. Reviewer performs an independent read-only review, preferably with a different model family for security-sensitive changes.
6. Lead consolidates evidence and recommends PASS, PASS WITH CONDITIONS or HOLD. The owner retains final authority for scope changes and gated actions.

**Implementation status:** these are accepted operating and architecture rules for the project. They do not claim that role orchestration, automatic model handoff, model provenance capture or durable cross-session context transfer are already implemented. Any implementation of those capabilities requires a separately scoped task and authorization.
