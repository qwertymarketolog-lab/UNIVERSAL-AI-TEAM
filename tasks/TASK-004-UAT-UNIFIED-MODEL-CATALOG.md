# TASK-004 — UAT Unified Model Catalog & OpenCode Integration

Status: **READY FOR ARCHITECT HANDOFF**
Priority: Critical
Owner approval: The owner explicitly approved this task on 2026-12-17.
Target implementation repository: `~/UNIVERSAL-AI-TEAM-INTEGRATION`
Canonical governance repository: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
Related specification: [UAT AI Command Center](../docs/dashboard/UAT-COMMAND-CENTER-SPEC.md)
Related handoff: [TASK-003](./TASK-003-UAT-DASHBOARD-ARCHITECT.md)

## 1. Objective

Implement one authoritative UAT Model Hub catalog and complete the integration path:

`OpenCode UI/CLI → UAT Model Hub (OpenAI-compatible API) → existing provider adapters/policies → OpenCode / AnyModel / Beget`

The owner-approved catalog target is the 46 model IDs observed in the owner's terminal on 2026-12-17:
- OpenCode: 11 IDs
- AnyModel: 3 IDs
- Beget: 32 IDs

These counts are **catalog discovery targets only**. They do not assert that every model is currently available, free, verified, or eligible for inference. Preserve the exact provider/model IDs from the current source configurations and live catalogs; do not fabricate or silently rename IDs.

## 2. Current evidence supplied by owner

Observed on 2026-12-17 (owner terminal output; Architect must reproduce before changing code):
- OpenCode CLI version: `1.19.6`.
- `opencode models` listed 11 `opencode/*`, 3 `anymodel/*`, and 32 `beget/*` entries.
- `~/.config/opencode/opencode.json` contains 32 Beget models and 3 AnyModel models; the OpenCode provider list is discovered by CLI output.
- Model Hub process was running as `python3 -m integrations.model_hub.server --host 127.0.0.1 --port 8787`.
- Process environment contained names `UAT_MODEL_HUB_TOKEN` and `UAT_MODEL_HUB_STORE` (values were not disclosed).
- Persistent store `~/.local/state/universal-ai-team/model-hub-catalog.json` contained 8 entries: 4 Beget + 4 OpenCode; no AnyModel entries.
- `integrations/model_hub/opencode-gateway.example.jsonc` declares only 2 models.
- unauthenticated `GET /v1/models` returned HTTP 401. Authenticated catalog response has not yet been reproduced.
- Dashboard showed 8 catalog records, all unverified; FREE-5 and BEGET-6 role levels were present.
- The current bootstrap restores a persisted catalog when available; AnyModel import is best-effort. The observed store may therefore be a previously persisted partial catalog, not proof that seed code only defines eight models.

Treat this as dated owner-provided evidence, not a substitute for fresh repository/runtime verification. Never print environment variable values, tokens, API keys, or credentials.

## 3. Mandatory preflight — before any write

Architect must:
1. Read central `AI_MANIFEST.md`, `AGENTS.md`, `governance/OPERATING_POLICY.md`, `governance/EVIDENCE_STANDARD.md`, `registry/PROJECTS.md`, relevant accepted ADRs, TASK-003 and the linked dashboard specification.
2. In the target local repository, read `AGENTS.md` and all relevant local instructions.
3. Record exact repository path, branch, HEAD, staged/unstaged/untracked state and relevant file hashes before writes.
4. Preserve all existing dirty work. Never use `git reset`, `git clean`, `git checkout`, `git stash`, history rewrite, or destructive cleanup.
5. Inspect current implementations and contracts before changing anything: `integrations/model_hub/{catalog,bootstrap,registry,anymodel_sync,router,gateway,server}.py`, `integrations/opencode/{provider_policy,dispatcher,model_selection,team_switch}.py`, `config/model-routing.json`, `config/dual-team-profiles.json`, OpenCode gateway example, persistence store schema, and relevant tests.
6. Reproduce the 46/8/2 discrepancy using safe, secret-redacted checks. Do not query or expose credential values.
7. Produce a short architecture and migration plan before implementation. Stop with HOLD if repository identity, worktree safety, provider contracts, or required authorization is unclear.

## 4. Approved implementation scope

The owner approves implementation in the local target repository, limited to this task:

### A. One authoritative catalog
- Make Model Hub's catalog the single source of truth for models exposed through the UAT gateway and dashboard.
- Import the 11 OpenCode, 3 AnyModel and 32 Beget discovery targets using authoritative local config/catalog sources and verified provider identifiers.
- Deduplicate deterministically by canonical provider + model ID.
- Preserve model metadata and provenance: source, last checked, verification state, price/currency, quota, availability, capabilities and context where actually known.
- Keep unknown values as UNKNOWN/None. Never infer zero price from a model name, suffix, provider label or free-tier assumption.
- Make bootstrap/sync idempotent and safe: transient provider/catalog failure must not delete known records; malformed entries are isolated and reported.
- Define explicit stale-data behavior and catalog refresh status.
- Persist changes atomically with schema validation and safe recovery. Do not silently overwrite a valid store with a partial/empty fetch.

### B. Gateway model exposure
- Remove the manually maintained two-model limitation from the gateway example/runtime path.
- Ensure authenticated `GET /v1/models` exposes the eligible catalog records with stable OpenAI-compatible IDs and truthful metadata.
- Generate any OpenCode provider model declarations from the same authoritative catalog/config generation path; avoid a second manually maintained list.
- Clearly distinguish registered models from currently eligible/routable models. Do not advertise a model as executable merely because it exists in the catalog.
- Keep authentication enforced. Never disable auth to make tests pass.

### C. Provider routing and admission
- Preserve the existing single UAT Dispatcher, existing provider policy/admission gates, and existing provider adapters. Do not create a second router, dispatcher, gateway, queue or competing catalog.
- Keep the three independent routes: OpenCode, AnyModel and Beget.
- Route only through verified provider-specific contracts. No invented API endpoints, request schemas, authentication behavior or model IDs.
- AnyModel integration must reuse the existing AnyModel catalog client and provider policy. Beget integration must use the existing approved adapter/contract if present; if absent or unverified, expose catalog metadata as UNKNOWN and mark inference integration HOLD rather than fabricating a working adapter.
- Never route recursively through `uatmodelhub`.
- Do not bypass provider_policy or Dispatcher admission.

### D. OpenCode integration
- Integrate OpenCode with the UAT gateway using a generated/maintainable provider configuration, retaining the configured environment-variable token reference.
- Preserve existing user configuration and backups. Do not edit `~/.config/opencode/opencode.json` automatically; prepare a reviewed patch/instructions for owner application if needed.
- Ensure model identifiers and provider namespace mapping are consistent end-to-end.
- Verify model discovery through the actual OpenCode CLI without performing paid inference.

### E. Dashboard and team invariants
- Dashboard counts and model rows must read from the same authoritative catalog as the gateway.
- Preserve FREE-5 (L1-L5), BEGET-6 (L1-L6), all existing role mappings and Auditor fixed to `opencode/nemotron-3.5-lightning-free`.
- Do not reinterpret generic team profiles as FREE-5/BEGET-6.
- Display UNKNOWN, UNVERIFIED, stale and blocked states truthfully.

## 5. Non-negotiable safety and scope limits

- No automatic paid fallback.
- No paid Beget inference, paid benchmark, or spending. Do not use any Beget API key in this task.
- No API keys, tokens or secrets in source, tests, reports, command output or Git.
- Do not reveal environment variable values. The previously reported Beget key exposure remains a security concern; do not assume it has been rotated.
- No changes to global OpenCode or Sleepytoken configuration; owner applies any generated config patch manually.
- No service restart, deployment, network exposure, firewall/permission changes, package installation or system-level changes without separate explicit approval.
- Keep services loopback-only.
- No deletion of existing model records merely because a provider is temporarily unavailable.
- Do not modify FREE-5/BEGET-6 role mappings or Auditor assignment.
- Do not modify unrelated dashboard modules or implement TASK-003's 16-module frontend as part of this task.

## 6. Required tests and verification

Add/update tests covering:
1. All 46 discovery targets imported exactly once when authoritative source data is available.
2. Correct per-provider counts and canonical IDs (11/3/32) with fixtures grounded in current source catalogs/config.
3. Unknown pricing remains UNKNOWN and is denied for free-only routing.
4. Unknown/stale quota or availability fails closed.
5. Partial/failed AnyModel or Beget catalog refresh does not erase previously persisted entries.
6. Atomic persistence, corrupted-store recovery, schema/version migration and idempotent repeated bootstrap.
7. Authenticated `/v1/models` returns the catalog; missing/invalid token returns 401.
8. Gateway output, dashboard API and generated OpenCode model list share the same catalog source.
9. No routing recursion; provider_policy and existing Dispatcher remain mandatory.
10. FREE-5/BEGET-6 levels, role mappings and Auditor invariant remain unchanged.
11. OpenCode model discovery smoke test is performed only if the installed CLI and local environment permit; otherwise mark UNVERIFIED with exact blocker.
12. No paid inference or external billable call is made.

Run the relevant existing and new test suites. Report exact commands, counts, failures, skipped checks and environment limitations. Do not claim live provider inference verified based only on mocks.

## 7. Delivery sequence

- **Phase A — Audit and reproduce:** read-only evidence, discrepancy root cause, source inventory and safe plan.
- **Phase B — Catalog and persistence:** canonical model inventory, importer/sync, persistence and tests.
- **Phase C — Gateway and OpenCode discovery:** dynamic catalog exposure, generated provider configuration, auth and CLI smoke checks.
- **Phase D — Dashboard consistency and regression:** shared catalog, FREE-5/BEGET-6 invariants, full tests and independent review.
- **Phase E — Handoff:** exact changed paths, before/after counts, test evidence, unresolved provider limitations, safe owner-run activation instructions and rollback plan.

Architect coordinates bounded engineering and independent QA/review. Avoid overlapping writes; use one active owner per file boundary. Do not mark the task DONE until verification evidence is supplied and owner-facing limitations are explicit.

## 8. Acceptance criteria

- The UAT catalog contains the 46 intended discovery targets (11 OpenCode + 3 AnyModel + 32 Beget), each uniquely keyed and provenance-tracked, provided the source definitions are verified.
- If any source cannot be authoritatively verified, its entries are not fabricated; report the exact shortfall and mark that provider/source HOLD.
- Authenticated Model Hub `/v1/models`, Dashboard catalog and generated OpenCode model list are derived from the same source of truth.
- Unauthenticated access remains 401.
- Existing Dispatcher, provider policy and provider adapters are reused; no duplicate execution infrastructure.
- FREE-5 and BEGET-6 remain intact; Auditor remains `opencode/nemotron-3.5-lightning-free`.
- UNKNOWN pricing/quota/availability remain fail-closed; no automatic paid fallback.
- No paid inference, spending, global config edits, service restarts or public network exposure.
- All relevant tests pass, or every failure/blocker is explicitly reported with evidence.
- All existing dirty work in the target repository is preserved.

## 9. Required Architect report

Return:
- current branch, HEAD, dirty state and exact target repository;
- root cause of 46 vs 8 vs 2, separated into VERIFIED and INFERRED findings;
- source-of-truth design and data flow;
- changed paths and rationale;
- exact provider source coverage (11/3/32 or evidence-backed shortfall);
- test commands and raw results;
- security/cost invariants verified;
- unresolved live-provider and activation blockers;
- rollback/recovery plan;
- final status: DONE, BLOCKED or HOLD — never a synthetic PASS.

**Owner instruction:** Execute TASK-004 within the scope above. Begin with mandatory read-only preflight and Phase A. Continue into implementation only after recording the preflight baseline and confirming the local worktree can be safely preserved. Any action outside this exact scope requires a separate owner approval.
