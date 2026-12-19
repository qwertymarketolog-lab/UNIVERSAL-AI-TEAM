# TASK-010 — M2.1 Integration Registry Hardening

- Status: VERIFIED — implementation and independent review complete; PR open, integration pending owner decision
- Priority: P1
- Project ID: universal-ai-team
- Repository: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
- Branch / base commit: `feat/m2.1-registry-hardening-20261219` / `48abede09effda94745e6d29ab465b87abb9507b`
- Verified implementation head: `b206682bf3af51af6c080ce0026369df4c7110fd`
- Worktree / environment: GitHub branch; no owner host or live services accessed
- Owner: Repository owner
- Lead: ChatGPT
- Assigned agents: None
- Created / updated: 2026-12-19

## Objective and rationale

Harden the M1 Integration Registry after M2 discovery integration. Correct health-check failure semantics, make discovery persistence atomic, prevent cross-adapter record ownership replacement, represent known applications absent from PATH as `not_found`, and secure/version SQLite storage.

## Scope

### Allowed paths/actions
- `integrations/registry_core/**`
- `integrations/discovery/read_only.py`
- `tests/registry_core/**`
- `tests/discovery/**`
- `integrations/registry_core/README.md`
- This task record and the Phase 5 status in `tasks/ROADMAP.md`
- A dedicated WP-2.1 GitHub Actions workflow for focused tests

### Forbidden paths/actions
- No changes to `main`, M1, M2, PR #14, or task-013.
- No merges, deployments, host access, service control, package installation, live application probes, remote endpoint calls, or model inference.
- No credential reads or writes.

## Permissions and approval
- Permission level: APPROVED_CODE_WRITE
- Owner approval reference: User instruction on 2026-12-19 to proceed with WP-2 M2.1 Registry hardening.
- Approval expiry / constraints: This task and the paths above only; no merge or host/runtime operations.

## Acceptance criteria
- [x] Failed/invalid health checks do not leave a stale `healthy` state; an unverified result is `unknown`, not fabricated `unhealthy`.
- [x] Discovery records and its success journal entry commit atomically; validation/collision failure leaves no partial records.
- [x] Existing integration IDs cannot be overwritten by a different adapter, including through registration and discovery.
- [x] Read-only discovery emits `not_found` for allowlisted applications absent from PATH, without claiming they are uninstalled.
- [x] Persistent SQLite DB is mode 0600, uses WAL and busy timeout, and records schema version; unsupported future schema fails closed.
- [x] Focused registry and discovery tests pass in fresh CI on the implementation head.
- [x] Malformed health-check payloads are rejected; stale health and connection observations are reset to `unknown`.
- [x] Existing M1/M2 behavior and read-only boundaries remain intact within the reviewed code and focused test scope.

## Dependencies and risks
- M2 branch commit `48abede09effda94745e6d29ab465b87abb9507b`.
- WAL requires a filesystem that supports SQLite WAL; fail clearly if unavailable.
- `not_found` means not found by this adapter's PATH lookup, not globally absent or uninstalled.
- No migration beyond bootstrapping existing unversioned M1 databases is introduced.
- **Residual concurrency risk (not included in this patch):** health_check/start/stop use read-modify-write flows that may overwrite newer fields if concurrent discovery/register updates the same record. This requires a separate design and task; it is not claimed fixed or verified here.
- No live owner-host database migration, application/runtime behavior, or endpoint verification was performed.

## Plan and handoffs
1. Add regression tests for each defect.
2. Implement store transaction/ownership and SQLite hardening.
3. Implement registry health/discovery semantics and discovery `not_found`.
4. Validate malformed health-check payload handling with regression coverage.
5. Run focused tests and compile checks in GitHub Actions.
6. Complete independent review of the exact implementation head.
7. Keep PR open; integration/merge requires a separate owner decision.

## Evidence

| Evidence ID | Claim | Status | Source | Timestamp (UTC) | Reference |
|---|---|---|---|---|---|
| WP2-BASE-01 | M2 branch and registry source inspected | VERIFIED | GitHub tree and file API | 2026-12-19 | `48abede09effda94745e6d29ab465b87abb9507b` |
| WP2-CI-01 | PR workflow on implementation head completed successfully | VERIFIED | GitHub Actions run #50455753378 | 2026-12-19 06:42 | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/actions/runs/50455753378 |
| WP2-CI-02 | Registry Core + SQLite: 21 tests passed | VERIFIED | Job 155683876223; log: `Ran 21 tests ... OK` | 2026-12-19 06:42 | PR workflow #50455753378 |
| WP2-CI-03 | Read-only Discovery: 9 tests passed | VERIFIED | Job 155683876433; log: `Ran 9 tests ... OK` | 2026-12-19 06:42 | PR workflow #50455753378 |
| WP2-CI-04 | `python -m compileall -q integrations tests` succeeded | VERIFIED | Job 155683876223; step completed successfully | 2026-12-19 06:42 | PR workflow #50455753378 |
| WP2-CI-05 | Independent push-triggered workflow also passed both jobs | VERIFIED | GitHub Actions run #50455749810; jobs 155683929560 and 155683929290 | 2026-12-19 06:42 | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/actions/runs/50455749810 |
| WP2-REV-01 | Independent review of malformed health-check response fix on implementation head | VERIFIED | Read-only source/patch review; PR #15 head `b206682bf3af51af6c080ce0026369df4c7110fd`; no review comments or requested changes found | 2026-12-19 | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/pull/15 |
| WP2-LIMIT-01 | Concurrent stale read-modify-write risk remains outside this patch | VERIFIED as residual review finding | Independent review of Registry operation flows | 2026-12-19 | PR #15; separate follow-up required |

## Verification
- CI environment: GitHub Actions, Python 3.12.
- PR workflow #50455753378: Registry Core + SQLite 21 PASS; Read-only Discovery 9 PASS; compileall PASS; overall SUCCESS.
- Push workflow #50455749810: Registry Core + SQLite 21 PASS; Read-only Discovery 9 PASS; compileall PASS; overall SUCCESS.
- Independent review target: implementation head `b206682bf3af51af6c080ce0026369df4c7110fd`.
- Review result: malformed payload container/type validation and reset-to-unknown behavior confirmed; regression cases for `None`, list, and invalid list-valued state fields present and exercised by CI.
- Reviewer: independent code-verification pass; review performed read-only.
- Scope limitation: focused CI and source review do not establish live database migration, host integration, concurrency safety, or production readiness.

## Rollback / recovery
- Revert the dedicated PR or individual commits. No database migration is destructive; schema version 0 is bootstrapped to 1 with `CREATE TABLE IF NOT EXISTS`.
- No merge performed. PR remains open and stacked on M2.

## Final report
- Result: VERIFIED — implementation, focused CI and independent review complete; integration pending owner decision.
- Implementation head / PR: `b206682bf3af51af6c080ce0026369df4c7110fd`; PR #15 https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/pull/15
- Changed paths: `.github/workflows/m2.1-registry-hardening.yml`, `integrations/registry_core/`, `integrations/discovery/read_only.py`, `tests/registry_core/`, `tests/discovery/`, `tasks/ROADMAP.md`, this task record.
- Tests: Registry 21 PASS; Discovery 9 PASS; compileall PASS; two independent workflow runs successful.
- Limitations: No local host/runtime verification; no live DB migration; concurrent stale read-modify-write risk remains a separate unresolved issue.
- Follow-up: Owner decision on staged integration; do not merge without explicit authorization.
