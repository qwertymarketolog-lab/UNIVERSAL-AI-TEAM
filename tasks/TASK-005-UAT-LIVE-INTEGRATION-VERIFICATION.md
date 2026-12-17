# TASK-005 — UAT Live Integration & Runtime Verification

**Status:** READY FOR EXECUTION  
**Depends on:** TASK-004 — UAT Unified Model Catalog & OpenCode Integration  
**Repository:** `~/UNIVERSAL-AI-TEAM-INTEGRATION`  
**Canonical architecture:** `docs/dashboard/UAT-COMMAND-CENTER-SPEC.md`  
**Implementation baseline:** existing dirty working tree; preserve it exactly.

## 1. Objective

Verify the operational state of the already implemented UAT integration without rebuilding or duplicating components.

The target architecture is:

`OpenCode → UAT Model Hub Gateway → existing Router / Provider Policy → existing Dispatcher → provider adapter`

The three supported routes remain independent:

- `UAT-OPENCODE` → `UAT-FREE-5`
- `UAT-ANYMODEL` → existing AnyModel admission path
- `UAT-BEGET` → `UAT-BEGET-6`

The purpose is to establish what is actually connected and operational, what is only configured, and what remains blocked.

## 2. Mandatory safety and scope

This task starts with a READ-ONLY preflight and runtime verification.

- Do not run `git reset`, `git clean`, `git checkout`, `git stash`, commit, push, merge, or other Git mutations.
- Preserve all staged, unstaged, and untracked work.
- Do not edit global OpenCode configuration (`~/.config/opencode/opencode.json`) or Sleepytoken configuration.
- Do not modify project files, service definitions, environment files, or persistent catalog data during the initial verification.
- Do not restart, stop, or replace running services.
- Do not expose, print, copy into reports, or request API keys, bearer tokens, or secret environment values.
- Do not perform paid inference, paid benchmarks, or paid fallback.
- Do not make external network calls unless separately approved.
- Do not disable or bypass Provider Policy, Dispatcher, quota checks, or admission controls.
- Do not infer that a model is free or available from its name, provider label, or presence in a config.
- Unknown price, quota, availability, or provider contract remains fail-closed.
- No automatic paid fallback.
- Auditor must remain `opencode/nemotron-3.5-lightning-free`.
- Do not create a second Model Hub, Router, Dispatcher, Gateway, or task queue.

If a test requires a configuration change, service restart, network access, secret handling, or inference request, stop that test and report the exact blocker. Request a separate owner authorization rather than proceeding.

## 3. Phase A — Preserve and establish baseline

Record, without changing anything:

1. Repository path, branch, HEAD, upstream relationship.
2. Full dirty-tree summary: staged, unstaged, and untracked paths.
3. Existing Model Hub and Dashboard process status, PIDs, bind addresses, and ports.
4. Existing service logs, with secrets redacted.
5. Existing persistent catalog path and safe metadata only (record count, provider counts, timestamps/version); never print credentials or secret values.
6. OpenCode version and configured provider/model identifiers, redacting all credentials and unrelated private values.
7. Existing test baseline relevant to Model Hub, OpenCode, Dashboard, and shared execution contracts.

Do not use destructive Git commands or alter the working tree.

## 4. Phase B — Runtime catalog and Gateway

Using only already-running local services and an already-authorized credential available through the existing process environment:

1. Verify Model Hub is bound to loopback only.
2. Verify authenticated `GET /v1/models` succeeds without displaying the bearer token.
3. Verify unauthenticated `GET /v1/models` is rejected.
4. Compare returned model IDs with the persisted catalog and bootstrap sources.
5. Report exact counts by provider and identify duplicates, missing records, unexpected records, and non-chat capabilities.
6. Verify every returned record's price, quota, availability, verification, and provenance fields are represented truthfully.
7. Verify unknown/unverified models are not presented as executable.
8. Verify Gateway errors do not disclose secrets or upstream credentials.

**Important:** 46 is the observed OpenCode runtime inventory count (11 OpenCode + 32 Beget chat + 3 AnyModel) and must be revalidated against current evidence. The 8 agent references/defaults and 2 Beget embedding models are separate inventory dimensions, not automatically 10 additional chat models. Embedding models must not be routed to chat-completion roles unless a separately verified embedding endpoint and capability contract exists.

Do not assume the Gateway returns 46 merely because OpenCode previously listed 46. The live response is the evidence.

## 5. Phase C — OpenCode integration

Without editing global configuration:

1. Verify installed OpenCode version.
2. Inspect the active configuration's provider ID, base URL, model declarations, and default model with all secrets redacted.
3. Determine whether OpenCode is currently pointed at the UAT Gateway or directly at provider endpoints.
4. Verify whether the Gateway provider is discoverable in OpenCode's runtime model list.
5. Compare model IDs and identify whether the UI/model picker, configured agent models, and Gateway catalog are different inventories.
6. Confirm the Auditor model remains fixed.
7. Do not claim end-to-end routing based solely on a config example or successful `opencode models` output.

If global configuration must change to complete the connection, stop and provide a proposed minimal diff for separate owner approval.

## 6. Phase D — Three route readiness

For each route, produce a separate evidence-based status:

### UAT-OPENCODE / FREE-5
- Profile and L1–L5 mappings load correctly.
- Only verified free candidates pass admission.
- Auditor remains the fixed Nemotron model.
- No Beget or paid fallback can occur.

### UAT-ANYMODEL
- Existing AnyModel catalog client and admission policy are used.
- Only fresh, active, inference-verified, zero-price candidates can pass.
- Unknown, stale, nonzero-price, or unverified entries are denied.
- No alias or automatic route bypasses policy.

### UAT-BEGET / BEGET-6
- Profile and L1–L6 mappings load correctly.
- Paid execution remains disabled unless an explicit owner authorization mechanism is present and validated.
- No paid inference is permitted in this task.
- No automatic paid fallback can occur.

For each route, distinguish:
- CONFIGURED
- CATALOGED
- ADMISSION-READY
- RUNTIME-CONNECTED
- INFERENCE-VERIFIED

Do not collapse these into a single “working” status.

## 7. Phase E — Dashboard consistency

Using the already-running loopback Dashboard:

1. Verify authenticated or loopback-authorized `/api/state` and `/api/models` responses as configured.
2. Compare Dashboard model IDs/counts with Gateway and persistent catalog.
3. Verify FREE-5 / BEGET-6 levels and Auditor.
4. Verify UNKNOWN values remain UNKNOWN.
5. Verify Dashboard does not imply live inference readiness where only catalog metadata exists.
6. Do not write config, edit models, rollback, or invoke mutation endpoints.

## 8. Phase F — Tests and regression evidence

Run relevant tests without changing source files or test fixtures:

- `tests/opencode`
- `tests/dashboard`
- `tests/shared`
- Relevant Model Hub HTTP/auth/bootstrap/persistence tests.

Report exact commands, exit codes, pass/fail counts, and subtest counts.

Also record the known unrelated race:
`tests/telegram-bot/test_uat_task_service.py::test_concurrent_execution_with_executor_latency_runs_once`

Do not label it harmless or fixed. It is a real concurrency issue outside TASK-005 unless new evidence changes that conclusion. Do not repair it under this task.

## 9. Required final report

Provide:

1. Baseline Git state and confirmation no Git/worktree mutations were performed.
2. Runtime process/bind status.
3. Gateway authentication results (never include token values).
4. Actual Gateway catalog count and exact provider breakdown.
5. Reconciliation of 46 / 8 / 2 with current evidence.
6. OpenCode configuration mode: direct providers or UAT Gateway.
7. Route readiness matrix for all three routes.
8. Dashboard/catalog consistency result.
9. Exact test results and known failures.
10. Limitations and every check blocked by missing authorization, network, secrets, or required changes.
11. Changed files: must be **none** for this read-only task.
12. Separate verdicts: PASS / FAIL / HOLD.

Overall status must be one of:
- **RUNTIME VERIFIED** — all permitted runtime checks pass and evidence proves the claimed integration.
- **PARTIALLY VERIFIED** — some runtime checks pass, but one or more integration layers remain unproven.
- **HOLD** — required evidence cannot be obtained safely or services are unavailable.
- **REJECTED** — a critical safety or architecture invariant is violated.

Do not mark RUNTIME VERIFIED if no end-to-end request has been safely verified. If an inference request is needed, stop and request explicit owner authorization for a separately scoped test. No paid inference is authorized by this task.

## 10. Completion boundary

TASK-005 is verification only. It does not authorize implementation changes, global configuration edits, service restarts, network exposure, paid requests, or fixes to unrelated concurrency defects. Any required changes must be proposed as a minimal, separately approved follow-up task.
