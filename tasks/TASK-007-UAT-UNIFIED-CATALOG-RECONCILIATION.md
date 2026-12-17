# TASK-007 — UAT Unified Catalog Reconciliation

**Status:** READY — Phase A/B READ-ONLY ONLY  
**Priority:** HIGH  
**Owner:** Project owner  
**Execution agent:** Architect  
**Repository under investigation:** `UNIVERSAL-AI-TEAM-INTEGRATION`  
**Governance repository:** `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`

## 1. Objective

Reconcile the UAT Model Hub catalog with the model inventory declared by the existing OpenCode configuration and the existing UAT team profiles, without losing current catalog records or weakening execution policy.

The target is a truthful, deduplicated catalog view of declared models, not automatic activation of every model. Catalog presence MUST NOT imply runtime availability, verified pricing, quota, or permission to execute.

## 2. Evidence supplied by the owner

Current local observations (must be rechecked read-only before relying on them):

- OpenCode global config: 32 Beget model entries and 3 AnyModel model entries.
- `opencode models`: 46 IDs total (reported as 11 OpenCode, 32 Beget, 3 AnyModel).
- Persisted Model Hub store: 8 records (4 Beget + 4 OpenCode).
- Dashboard `/api/state`: 8 total, 0 ACTIVE, 0 INACTIVE, 8 UNKNOWN.
- Model Hub authenticated `/v1/models`: 8 records.
- Team profile file: FREE-5 has 5 levels and 9 role mappings; BEGET-6 has 6 levels and 10 role mappings.
- Auditor: `opencode/nemotron-3.5-lightning-free`.
- Model Hub bootstrap currently restores a valid persisted catalog; on restore it does not visibly reconcile all current OpenCode/Beget seeds into the restored catalog.
- AnyModel live catalog access has encountered a Cloudflare 1010 browser-signature denial. Do not retry, spoof identity, rotate IP, use proxies, or bypass the site's controls.

These are leads, not permission to expose secrets or change runtime state. Reconfirm exact source files and model counts without printing API keys, tokens, or credential values.

## 3. Mandatory invariants

1. Preserve all existing local changes and untracked files. Do not use destructive Git operations.
2. Do not modify global OpenCode configuration, Sleepytoken configuration, credentials, or service environment.
3. Do not restart, stop, or signal any process or service.
4. Do not perform paid inference, benchmark requests, provider health probes that incur charges, or GPU provisioning.
5. Do not download model weights or large artifacts.
6. Do not retry or bypass the AnyModel Cloudflare 1010 restriction.
7. Do not add a second Model Hub, Router, Dispatcher, task queue, or execution path.
8. Keep the existing Dispatcher and provider_policy admission gate authoritative.
9. Preserve UAT-FREE-5 (5 levels), UAT-BEGET-6 (6 levels), all existing role/model mappings, and the fixed Auditor model.
10. UNKNOWN price, quota, availability, and verification remain UNKNOWN and fail closed. Model names, suffixes, config declarations, and catalog presence are not evidence of zero price or runtime availability.
11. No automatic paid fallback. Paid execution requires the existing explicit owner authorization.
12. Never print or copy secrets into reports, generated files, browser responses, logs, or Git.

## 4. Phase A — READ-ONLY source and reconciliation audit

Inspect and report:

- All model inventory sources: global OpenCode config (read-only), `opencode models` output semantics, `config/model-routing.json`, `config/dual-team-profiles.json`, existing Hub persisted store, bootstrap code, and gateway `/v1/models`.
- Explain precisely what the reported 46 IDs represent and whether the 11/32/3 partition is supported by evidence.
- Identify the source of each model ID and its namespace transformation, if any. Do not silently rewrite IDs.
- Compare the 8 persisted records with every declared source. Produce exact missing, extra, duplicate, and conflicting-ID lists.
- Determine whether the persisted catalog is stale and why. Trace bootstrap restore, seed merge, AnyModel sync, and persistence behavior.
- Inspect catalog validation and serialization for backward compatibility, unknown fields, duplicate handling, and safe failure behavior.
- Inspect dashboard API state and frontend/read-only dashboard code. Explain why the live response has valid levels/roles under `levels` and `roles`, while the earlier `team_levels` lookup returned an empty object. Do not change API behavior in Phase A.
- Check whether model identity collisions can occur across providers and whether full IDs are consistently used.
- Assess how to retain source provenance and timestamps without implying availability or price verification.

**Phase A deliverable:** evidence-backed audit report with source paths/line references, reconciliation table, exact counts, discrepancies, risks, and a minimal root-cause statement. No file edits.

## 5. Phase B — Safe implementation design (still READ-ONLY)

Propose a minimal, additive reconciliation design. It should:

- Merge trusted local declarations into a restored catalog without deleting existing records.
- Be idempotent and deterministic.
- Preserve richer existing metadata when a source provides no replacement; define explicit conflict precedence and never overwrite verified facts with weaker declarations.
- Add declared model entries with UNKNOWN price/quota/availability and UNVERIFIED status unless independently verified evidence exists.
- Keep provider/model full IDs stable and deduplicate only exact canonical identities.
- Preserve AnyModel records already in the store even when the external catalog is unavailable; do not make a network retry a prerequisite for startup.
- Keep the AnyModel sync failure reason visible and truthful.
- Expose catalog source counts and reconciliation diagnostics through an appropriate existing API, without leaking secrets.
- Make Dashboard consume the actual API contract and display levels/roles correctly, with tests for both profiles.
- Define migration/rollback and backup strategy for the persisted JSON store. Do not edit the live store.
- Include test cases for fresh bootstrap, restore+merge, repeated bootstrap, corrupt store, partial source failure, conflicting metadata, duplicate IDs, and no privilege escalation.

**Phase B deliverable:** implementation plan, file-level change list, API contract proposal, migration/rollback plan, test plan, and explicit statement of what remains unverified.

## 6. Phase C — IMPLEMENTATION HOLD

Do NOT implement Phase C as part of this task execution.

Implementation requires the owner to review the Phase A/B report and explicitly authorize the exact file scope and migration steps in a separate instruction/task. Until then: no source edits, no formatting rewrites, no generated files, no config writes, no catalog-store writes, no process changes.

## 7. Required verification/report format

Return:

1. Current branch and Git status summary (read-only; do not stage or commit).
2. Current process/port status only if already observable without changing anything.
3. Source inventory table with counts and provenance.
4. Exact 46-versus-8 reconciliation results.
5. Root cause(s), distinguishing confirmed facts from hypotheses.
6. Dashboard levels/roles API finding.
7. Security and execution-policy impact assessment.
8. Phase B implementation plan and rollback/test plan.
9. Explicit list of actions NOT performed.

Do not claim models are executable merely because they appear in a catalog. Do not claim a live provider catalog was fetched unless it was actually fetched successfully.

## 8. Start instruction

Start with Phase A READ-ONLY. Then complete Phase B design. Stop and return the report for owner review. Do not begin Phase C.
