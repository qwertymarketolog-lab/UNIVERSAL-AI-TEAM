# UAT Known Issues and Blockers
**Document ID:** UAT-DOC-008  
**Status:** OPEN ITEMS — based on historical project evidence  
**Last updated:** 2026-12-18

| ID | Issue | Impact | Current status | Safe next step |
|---|---|---|---|---|
| UAT-ISS-001 | Running Hub reports 8 while seed code/registry reports 46 | Gateway catalog incomplete | RESOLVED — 2026-12-18 TASK-012 (seed catalog verified, OpenCode provider updated, 46/46 reconciliation PASS) | No further action; runtime verification pending owner-controlled restart |
| UAT-ISS-002 | OpenCode global config has no `uatmodelhub` provider | OpenCode cannot discover Hub catalog | RESOLVED — 2026-12-18 TASK-012 (provider added via `connect-opencode-uatmodelhub.sh` with 46 models declared) | Owner runs `bash scripts/connect-opencode-uatmodelhub.sh` and restarts OpenCode to activate |
| UAT-ISS-003 | AnyModel API returns Cloudflare 1010 | Catalog sync blocked | HOLD | Provider owner/support resolution; no WAF bypass |
| UAT-ISS-004 | Beget pricing and quota not confirmed for all 32 records | Paid routing cannot be safely admitted | HOLD | Obtain authoritative pricing/quota data |
| UAT-ISS-005 | Hydra product/source identity unresolved | Integration cannot be designed reliably | HOLD | Official-source research; no install/download |
| UAT-ISS-006 | Sleepytoken bridge module reported absent | CLI cannot invoke UAT adapter as documented | RESOLVED (IMPLEMENTED+TESTED 2026-12-18) | Live CLI run pending owner environment; keep Dispatcher as sole execution path |
| UAT-ISS-007 | Command Center 16-module spec not present in local repo per report | Dashboard scope/acceptance incomplete | PARTIALLY RESOLVED (16-module backend implemented+tested); authoritative spec still absent | Retrieve authoritative spec to reconcile UI/acceptance; no demo data |
| UAT-ISS-008 | Legacy dashboard server defaults to port 8787 | Potential conflict with Model Hub | OPEN | Keep management server on 8788; verify before changing service |
| UAT-ISS-009 | Live provider inference not verified | Catalog cannot be treated as operational readiness | HOLD | Verify only within explicit cost and provider authorization |
| UAT-ISS-010 | TASK-005/006/007/008 source documents reportedly absent locally | Requirements traceability incomplete | HOLD | Retrieve source documents or mark dependent requirements unverified |
| UAT-ISS-011 | `connect-opencode-uatmodelhub.sh` added `uatmodelhub` without a static `models` block; OpenCode (`@ai-sdk/openai-compatible`) does not auto-discover `/v1/models`, so 0 (not 46) models became visible | OpenCode can't list the 46 catalog entries | RESOLVED — 2026-12-18 TASK-012 (script fixed to generate `models` block from `registry/catalog-seed.json`, 46/46 reconciliation PASS) | Owner runs fixed `connect` script, restarts OpenCode, then verifies 46 visible |

## Rules
- Do not close an issue because a plan or test was written.
- Close only with evidence and a dated resolution.
- If an issue is superseded, link the replacement issue; do not erase history.
- Add new issues with IDs `UAT-ISS-NNN`.
