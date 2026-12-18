# Stage 1 — Routing Consolidation — Checkpoint

- Status: `IMPLEMENTED` (awaiting independent Auditor review)
- Repository: `/root/UNIVERSAL-AI-TEAM-INTEGRATION`
- Branch: `integration/uat-unified-20261217`
- HEAD (before edits): `eb0e02e201c334b0024f69cd5b08e04c989c0f3e`
- Checkpoint created: 2026-12-17
- Role: Architect (read-only audit → consolidation plan → implementation)

## Scope (owner-approved Stage 1)

1. Define a single canonical routing mechanism.
2. Remove divergence between `model_selection.py`, `provider_policy.py`,
   `dispatcher.py` and Telegram `router.py`.
3. Synchronize role catalogs.
4. Add routing conformance tests.
5. Preserve existing interface compatibility.

## Hard constraints (owner)

- No OpenCode global config changes.
- No Beget / AnyModel inference.
- No paid fallback.
- No Telegram → real execution wiring.
- No Host Adapter / Auditor permission changes.
- No computer-interaction implementation.
- No commit / push / merge.
- Preserve all staged, unstaged and untracked changes.
- No git reset / clean / checkout / stash.

## Pre-edit state (VERIFIED)

- `git diff --check`: clean (no whitespace errors).
- `git status --short`: mixed staged (`M `/`A `), unstaged (` M`/`AM`), untracked (`??`).
- Full test baseline: `290 passed, 143 subtests passed`.

## Routing landscape (VERIFIED by code + tests)

Three independent routing paths exist today:

1. `integrations/opencode/model_selection.py`
   - `classify_task` (L1–L6), `roles_for_level`, `select_model`,
     `build_team_route`.
   - Admission: `runtime[model].active` AND `pricing_status == "verified_free"`.
   - `ModelRuntime` dataclass carries `active`, `pricing_status`, `capabilities`.

2. `integrations/telegram-bot/router.py`
   - `classify_level`, `build_route`, `active_model_ids`, `format_route`.
   - Admission: skip `beget/*` when `paid_models_enabled` false, then
     `candidate in available` (active models from OpenCode `/provider`).
   - Output shape differs (`selected_model`, `eligible_candidates`,
     `NO_ACTIVE_MODEL`, `HOLD_NO_ACTIVE_MODELS`).

3. `integrations/opencode/dispatcher.py`
   - `build_plan` / `validate_plan` / `dispatch_plan`.
   - Admission: `provider_policy.evaluate_admission` (opencode `*-free` /
     allowlist; anymodel zero-price catalog; unknown → DENY).
   - `ROLE_TO_AGENT` maps roles to OpenCode agents.

`integrations/opencode/provider_policy.py` is already the most complete
fail-closed admission gate and is the natural canonical mechanism.

## Role catalog divergence (VERIFIED)

- `config/model-routing.json` canonical roles: `lead`, `architect`, `coder`,
  `qa`, `auditor`, `researcher`, `designer`, `project_manager`, `devops`,
  `security`, `analyst`, `content_manager`.
- `bot.py TEAM_ROLES` uses non-canonical names: `manager` (not
  `project_manager`), `marketing` (not in config), `content` (not
  `content_manager`). This is a display-only catalogue in the bot, but it
  diverges from the canonical role set.
- `team_profiles.py PROFILE_ROLES` uses `build` (not `devops`). This is a
  deliberate, test-encoded divergence: `test_team_profiles.py` asserts
  `devops` and `project_manager` are `unmapped_roles` for profile routes.
  Profiles are PLAN_ONLY declarations; they are NOT the execution router.

## Decision (proposed, pending implementation)

- Canonical admission = `provider_policy.evaluate_admission` (already the
  strictest, fail-closed gate).
- `model_selection.select_model` and `router.build_route` become thin,
  compatible wrappers that delegate admission to `provider_policy` while
  preserving their existing public output shapes (so existing tests and
  callers keep working).
- Role catalog: keep `config/model-routing.json` as the single source of
  truth. Add a conformance test that asserts `bot.py TEAM_ROLES` maps onto
  canonical roles (or documents the display-only aliases). Do NOT rename
  `build` in profiles (test-encoded contract).
- Add `tests/opencode/test_routing_conformance.py` proving all three paths
  produce identical level classification and identical free-model admission
  for the same input.

## Files in scope (Stage 1 only)

- `integrations/opencode/model_selection.py` (thin admission delegation)
- `integrations/telegram-bot/router.py` (thin admission delegation)
- `tests/opencode/test_routing_conformance.py` (new)
- Possibly `integrations/telegram-bot/bot.py` (role alias mapping only, if
  needed for conformance; otherwise leave untouched)

## Files explicitly OUT of scope (do not touch)

- `integrations/opencode/dispatcher.py` (already canonical via provider_policy)
- `integrations/opencode/provider_policy.py` (canonical gate)
- `integrations/opencode/team_profiles.py` (test-encoded `build` contract)
- `config/model-routing.json` (source of truth; no schema change)
- `integrations/host-adapter/*`, `integrations/audit-orchestrator/*`
- `integrations/telegram-bot/uat_task_service.py`, `task_store.py`,
  `host_adapter_policy.py`, `principal_provider.py`
- `integrations/dashboard/*`

## Next action

Implement Stage 1 edits, then run full pytest + `git diff --check`, then
hand off to independent Auditor (read-only).

## Implementation result (VERIFIED)

### Changes made

1. `integrations/opencode/provider_policy.py` (untracked, new helper)
   - Added `admitted_free_candidates(candidates, *, policy, active_models, ...)`
     — the single canonical admission gate delegating to `evaluate_admission`.

2. `integrations/opencode/model_selection.py`
   - `select_model` now delegates admission to `admitted_free_candidates`
     instead of trusting caller-supplied `runtime[model].pricing_status`.
   - Fixes a safety hole: a `beget/*` model could previously be selected if a
     caller mislabeled it `verified_free`. Now provider + `-free` suffix +
     active-runtime are all enforced by the canonical gate.

3. `integrations/telegram-bot/router.py`
   - `build_route` now delegates admission to `admitted_free_candidates`
     (path-based import of `provider_policy.py`), replacing the duplicated
     `beget` filter + `candidate in available` check.

4. `tests/opencode/test_model_selection.py`
   - `test_inactive_candidate_is_skipped`: now asserts fail-closed (no fallback
     to `big-pickle`/beget) when the only `-free` lead candidate is inactive.
   - `test_unknown_pricing_denied`: now uses `opencode/big-pickle` (non-free)
     to prove the canonical gate derives free-ness from model ID, not the
     caller's `pricing_status` attestation.

5. `tests/integration/test_hybrid_system.py`
   - `test_unknown_pricing_is_not_treated_as_free`: same canonical semantics.

6. `tests/opencode/test_routing_conformance.py` (new)
   - Proves classification agreement (L1–L6) across `classify_task` and
     `classify_level`; admission agreement across `select_model`, `router` and
     the canonical gate; paid/unknown models never admitted; role catalog
     consistency (`role_candidates` == `role_labels_ru`; dispatcher
     `ROLE_TO_AGENT`/`ROLE_LABELS` cover all canonical roles).

### Files NOT changed (out of scope, preserved)

- `integrations/opencode/dispatcher.py` (already canonical via provider_policy)
- `integrations/opencode/team_profiles.py` (test-encoded `build` contract)
- `config/model-routing.json` (source of truth; no schema change)
- `integrations/host-adapter/*`, `integrations/audit-orchestrator/*`
- `integrations/telegram-bot/uat_task_service.py`, `task_store.py`,
  `host_adapter_policy.py`, `principal_provider.py`, `bot.py`
- `integrations/dashboard/*`

### Verification

- Full pytest: `298 passed, 185 subtests passed` (baseline was 290/143).
- `git diff --check`: clean.
- Paid flags remain `false` in `config/model-routing.json`
  (`paid_models_enabled`, `automatic_paid_fallback`).
- No Beget / AnyModel inference; no paid fallback; no Telegram execution wiring.

### Role catalog note (documented, not renamed)

`bot.py TEAM_ROLES` uses display aliases (`manager`, `marketing`, `content`)
that differ from canonical config roles (`project_manager`, `content_manager`;
`marketing` has no canonical routing role). These are UI-only and do not affect
routing. `team_profiles.py` uses `build` (not `devops`) as a deliberate,
test-encoded PLAN_ONLY profile role. Both divergences are now pinned by
conformance tests rather than silently drifting.

## Next action (post-implementation)

Hand off to independent Auditor (read-only) for review of the diff and
conformance tests.