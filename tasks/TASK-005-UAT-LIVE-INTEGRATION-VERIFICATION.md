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
- Do not expose, print, copy into reports, or request API keys, bearer tokens, session cookies, or secret environment values.
- Do not perform paid inference, paid benchmarks, or paid fallback.
- Do not disable or bypass Provider Policy, Dispatcher, quota checks, or admission controls.
- Do not infer that a model is free or available from its name, provider label, or presence in a config.
- Unknown price, quota, availability, or provider contract remains fail-closed.
- No automatic paid fallback.
- Auditor must remain `opencode/nemotron-3.5-lightning-free`.
- Do not create a second Model Hub, Router, Dispatcher, Gateway, or task queue.

**Owner authorization added:** public AnyModel catalog/documentation lookup and read-only catalog metadata retrieval are authorized for TASK-005. This is limited to official public AnyModel pages and read-only catalog/status endpoints using an already configured credential or browser session. Never request the user to paste a key or cookie. Never print secrets. Do not call inference, balance/top-up, purchase, or mutation endpoints. If authenticated catalog retrieval cannot be performed safely using an existing credential/session, stop and report HOLD; do not ask for or expose credentials.

If a test requires a configuration change, service restart, secret disclosure, paid inference, or mutation endpoint, stop that test and report the exact blocker. Request a separate owner authorization rather than proceeding.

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

## 5. Phase C — AnyModel official catalog discovery and synchronization assessment

Use official sources:

- Public catalog and pricing/capability reference: `https://anymodel.org/ru/models` and the user's catalog page `https://anymodel.org/app/model-catalog`.
- Official API integration documentation: `https://anymodel.org/ru/skills/anymodel/anymodel-api`.
- OpenAI-compatible API base: `https://anymodel.org/v1`.
- The documented authenticated `GET /v1/models` endpoint is the authoritative list of model IDs exposed to the configured API key. Do not substitute guessed IDs or a scraped browser list for this response.
- The account-specific web catalog may expose additional metadata. Treat any undocumented/private `/api/me/*` or `/api/status/*` endpoints as unverified until confirmed by official documentation or safe observation of the official site; do not build a dependency on an undocumented endpoint.

Tasks:

1. Record public catalog's current advertised model count and date/time of observation.
2. Retrieve the current key-scoped `GET /v1/models` response only if an existing authorized credential is already available in the local process environment. Never print it or include it in shell history.
3. Compare key-scoped IDs with the three legacy AnyModel IDs in OpenCode config and existing Model Hub records.
4. Classify each entry by capability using documented/source-provided metadata: chat/text, reasoning/decision, embeddings, reranking, image, audio, video, moderation, or other. Do not assume every catalog item supports `/v1/chat/completions`.
5. Capture price, currency, input/output unit, context window, capability, availability/status, source, and observation timestamp only when supplied by a trustworthy source. Unknown fields remain UNKNOWN/null.
6. Separate public catalog inventory from key-scoped API availability. The public catalog count is not proof that all models are enabled for the user's account/key.
7. Do not assume any AnyModel model is free. AnyModel is pay-per-use; zero-price admission requires explicit, fresh, trustworthy price evidence for that exact model and applicable endpoint.
8. Compare the AnyModel catalog importer already present in UAT with the official response schema. Report schema mismatches, missing metadata, unsupported modalities, and records skipped.
9. Assess whether the existing `AnyModelCatalogSync` can ingest the complete authoritative list without losing provenance or overwriting known-good records with UNKNOWN. Do not modify code or persistent data in this task.
10. Recommend a minimal follow-up implementation only if required. Do not implement it under TASK-005.

No inference, embedding, image, audio, video, moderation, balance, purchase, or top-up requests are authorized by this phase.

## 6. Phase D — OpenCode integration

Without editing global configuration:

1. Verify installed OpenCode version.
2. Inspect the active configuration's provider ID, base URL, model declarations, and default model with all secrets redacted.
3. Determine whether OpenCode is currently pointed at the UAT Gateway or directly at provider endpoints.
4. Verify whether the Gateway provider is discoverable in OpenCode's runtime model list.
5. Compare model IDs and identify whether the UI/model picker, configured agent models, and Gateway catalog are different inventories.
6. Confirm the Auditor model remains fixed.
7. Do not claim end-to-end routing based solely on a config example or successful `opencode models` output.

If global configuration must change to complete the connection, stop and provide a proposed minimal diff for separate owner approval.

## 7. Phase E — Three route readiness

For each route, produce a separate evidence-based status:

### UAT-OPENCODE / FREE-5
- Profile and L1–L5 mappings load correctly.
- Only verified free candidates pass admission.
- Auditor remains the fixed Nemotron model.
- No Beget or paid fallback can occur.

### UAT-ANYMODEL
- Existing AnyModel catalog client and admission policy are used.
- Current key-scoped model IDs are reconciled with the public catalog and local catalog.
- Only fresh, active, inference-verified, zero-price candidates can pass under the existing free-only policy.
- Unknown, stale, nonzero-price, or unverified entries are denied.
- No alias or automatic route bypasses policy.
- Paid AnyModel use remains outside this task and requires separate explicit owner authorization.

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

## 8. Phase F — Dashboard consistency

Using the already-running loopback Dashboard:

1. Verify authenticated or loopback-authorized `/api/state` and `/api/models` responses as configured.
2. Compare Dashboard model IDs/counts with Gateway and persistent catalog.
3. Verify FREE-5 / BEGET-6 levels and Auditor.
4. Verify UNKNOWN values remain UNKNOWN.
5. Verify Dashboard does not imply live inference readiness where only catalog metadata exists.
6. Do not write config, edit models, rollback, or invoke mutation endpoints.

## 9. Phase G — Tests and regression evidence

Run relevant tests without changing source files or test fixtures:

- `tests/opencode`
- `tests/dashboard`
- `tests/shared`
- Relevant Model Hub HTTP/auth/bootstrap/persistence tests.

Report exact commands, exit codes, pass/fail counts, and subtest counts.

Also record the known unrelated race:
`tests/telegram-bot/test_uat_task_service.py::test_concurrent_execution_with_executor_latency_runs_once`

Do not label it harmless or fixed. It is a real concurrency issue outside TASK-005 unless new evidence changes that conclusion. Do not repair it under this task.

## 10. Required final report

Provide:

1. Baseline Git state and confirmation no Git/worktree mutations were performed.
2. Runtime process/bind status.
3. Gateway authentication results (never include token values).
4. Actual Gateway catalog count and exact provider breakdown.
5. Reconciliation of 46 / 8 / 2 with current evidence.
6. AnyModel public catalog count, key-scoped model count, exact ID diff, capability breakdown, and source timestamps.
7. OpenCode configuration mode: direct providers or UAT Gateway.
8. Route readiness matrix for all three routes.
9. Dashboard/catalog consistency result.
10. Exact test results and known failures.
11. Limitations and every check blocked by missing authorization, network, secrets, or required changes.
12. Changed files: must be **none** for this read-only task.
13. Separate verdicts: PASS / FAIL / HOLD.

Overall status must be one of:
- **RUNTIME VERIFIED** — all permitted runtime checks pass and evidence proves the claimed integration.
- **PARTIALLY VERIFIED** — some runtime checks pass, but one or more integration layers remain unproven.
- **HOLD** — required evidence cannot be obtained safely or services are unavailable.
- **REJECTED** — a critical safety or architecture invariant is violated.

Do not mark RUNTIME VERIFIED if no end-to-end request has been safely verified. If an inference request is needed, stop and request explicit owner authorization for a separately scoped test. No paid inference is authorized by this task.

## 11. Completion boundary

TASK-005 is verification only. It does not authorize implementation changes, global configuration edits, service restarts, network exposure, paid requests, or fixes to unrelated concurrency defects. Any required changes must be proposed as a minimal, separately approved follow-up task.
