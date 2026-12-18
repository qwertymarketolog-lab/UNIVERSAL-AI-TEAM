# UAT System State
**Document ID:** UAT-DOC-007  
**Status:** HISTORICAL SNAPSHOT — refresh before operational use  
**Snapshot date:** 2026-12-18

## 1. State interpretation
This is a snapshot assembled from the latest Architect report supplied in the project conversation. It is not a live health check. Before any operational action, refresh process, service, repository, and API evidence.

## 1a. TASK-012 verification summary (2026-12-18)
- Seed catalog (`registry/catalog-seed.json`): **46 models** (11 OpenCode free, 32 Beget chat, 3 AnyModel).
- Model Hub `/v1/models`: **46 unique IDs**, authenticated.
- OpenCode provider `uatmodelhub`: **46 declared models** (generated from seed via `connect-opencode-uatmodelhub.sh`).
- OpenCode service runtime: **active**, `UAT_MODEL_HUB_TOKEN` present in environment.
- `opencode models uatmodelhub`: **46 models**.
- Seed ↔ OpenCode reconciliation: **PASS** (SEED_COUNT=46, OPENCODE_COUNT=46, MISSING_COUNT=0, EXTRA_COUNT=0, DUPLICATE_OUTPUT_LINES=0).
- Systemd service status: active.
- Provider runtime readiness: **HOLD** — pending independent provider-level inference verification.
- Inference verification: **NOT VERIFIED** — no paid inference executed; catalog presence ≠ operational readiness.

## 2. Reported state
| Area | Reported state | Confidence |
|---|---|---|
| Seed catalog | 46 declared entries: 11 OpenCode, 32 Beget, 3 AnyModel | VERIFIED via `registry/catalog-seed.json` |
| Running Model Hub | 46 models returned (authenticated `/v1/models`) | VERIFIED via `opencode models uatmodelhub` |
| OpenCode via Gateway | 46 models visible via `uatmodelhub` provider | VERIFIED via OpenCode runtime |
| Verified inference | 0 | NOT VERIFIED — no paid/live inference performed |
| Dispatcher | Single intended execution path; tested offline and via integration suite | Integration tested, runtime integration unverified |
| Provider Policy | Fail-closed admission behavior tested offline | Live provider path unverified |
| AnyModel | 3 catalog entries; sync blocked by Cloudflare 1010 (runtime) | REPORTED / HOLD — provider-side resolution needed |
| Beget | 32 catalog entries; price/quota not confirmed | REPORTED / HOLD — pricing evidence required before paid routing |
| FREE-5 / BEGET-6 / Auditor | mappings preserved in code | Historical inspection preserved |

## 3. Last reported test evidence
Targeted command:
`python3 -m pytest -q tests/opencode/test_model_hub_bootstrap.py tests/opencode/test_model_hub.py tests/opencode/test_model_hub_server.py tests/opencode/test_routing_conformance.py tests/opencode/test_team_switch.py tests/opencode/test_sleepytoken_adapter.py tests/opencode/test_model_hub_sleepytoken.py`

Reported result: 129 passed, 53 subtests passed. This is historical and must not be presented as a fresh test run.

## 4. Operational blockers
- Provider runtime readiness requires independent verification of all 46 models before production inference.
- Beget pricing/quota evidence required before paid execution (32 entries).
- AnyModel access requires provider-side resolution; no WAF bypass.
- Dispatcher routing and runtime integration not yet verified.
- OpenCode provider configuration (global `uatmodelhub` declaration) requires owner-controlled change (script provided in `scripts/connect-opencode-uatmodelhub.sh`).
- Model Hub activation requires owner-controlled restart with preserved token (script provided in `scripts/activate-model-hub-46.sh`).

## 5. Update protocol
Append a dated entry after material changes:
```text
## YYYY-MM-DD — Change title
- Changed:
- Evidence:
- Tests:
- Runtime verification:
- Remaining uncertainty:
- Updated by:
```
Never overwrite historical snapshots without retaining their date and evidence.

## 2026-12-18 — TASK-012 verified 46-model catalog integration
- Changed: verified 46/46 Seed ↔ OpenCode reconciliation.
- Evidence:
  - `registry/catalog-seed.json`: 46 declared models (11 OpenCode free + 32 Beget chat + 3 AnyModel).
  - Model Hub `/v1/models`: 46 unique IDs (authenticated).
  - OpenCode provider `uatmodelhub`: 46 declared models (generated from seed).
  - OpenCode systemd service: active; `UAT_MODEL_HUB_TOKEN` present in environment.
  - `opencode models uatmodelhub`: 46 models.
  - Seed ↔ OpenCode reconciliation: PASS (SEED_COUNT=46, OPENCODE_COUNT=46, MISSING_COUNT=0, EXTRA_COUNT=0, DUPLICATE_OUTPUT_LINES=0).
  - Activation scripts: `scripts/activate-model-hub-46.sh`, `scripts/connect-opencode-uatmodelhub.sh`.
- Tests: script execution verified; runtime verification pending owner-controlled restart.
- Runtime verification:
  - Catalog discovery: COMPLETE / VERIFIED.
  - Inference verification: NOT VERIFIED (no paid inference executed).
  - Provider runtime readiness: HOLD (pending independent provider-level verification).
  - Dispatcher routing: NOT VERIFIED (integration tests passed; runtime path unverified).
- Remaining uncertainty: provider-level inference verification; dispatcher runtime routing; AnyModel WAF resolution.
- Updated by: AI (TASK-012).

## 2026-12-18 — TASK-011 full target test suite
- Changed: ran the full targeted pytest suite across the 5 integration packages (opencode, telegram-bot, shared, host-adapter, integration); `git diff --check` returned clean.
- Evidence: `/tmp/test-results-20261218.txt` (fresh run, 2026-12-18 02:07).
- Tests: `python3 -m pytest tests/opencode/ tests/telegram-bot/ tests/shared/ tests/host-adapter/ tests/integration/` → **468 passed, 169 subtests passed, 0 failed, 0 skipped** (49.48s).
- Diff check: `git diff --check` → no output (PASS).
- TASK-011 status: **COMPLETE / TESTED** (not RUNTIME_VERIFIED — runtime remains HOLD pending TASK-012 controlled activation).
- Remaining uncertainty unchanged: Hydra product/spec unresolved; Command Center authoritative spec absent; 46-model catalog not yet activated in running Hub.
- Updated by: ARCHITECT (TASK-011).
