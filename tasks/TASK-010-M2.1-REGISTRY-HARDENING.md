# TASK-010 — M2.1 Integration Registry Hardening

- Status: VERIFY — implementation complete; PR review pending
- Priority: P1
- Project ID: universal-ai-team
- Repository: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
- Branch / base commit: `feat/m2.1-registry-hardening-20261219` / `48abede09effda94745e6d29ab465b87abb9507b`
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
- [x] Focused registry and discovery tests pass in fresh CI on this branch head.
- [x] Existing M1/M2 behavior and read-only boundaries remain intact.

## Dependencies and risks
- M2 branch commit `48abede09effda94745e6d29ab465b87abb9507b`.
- WAL requires a filesystem that supports SQLite WAL; fail clearly if unavailable.
- `not_found` means not found by this adapter's PATH lookup, not globally absent or uninstalled.
- No migration beyond bootstrapping existing unversioned M1 databases is introduced.

## Plan and handoffs
1. Add regression tests for each defect.
2. Implement store transaction/ownership and SQLite hardening.
3. Implement registry health/discovery semantics and discovery `not_found`.
4. Run focused tests and compile checks in GitHub Actions.
5. Open a review PR targeting M2; do not merge.

## Evidence

| Evidence ID | Claim | Status | Source | Timestamp | Reference |
|---|---|---|---|---|---|
| WP2-BASE-01 | M2 branch and registry source inspected | VERIFIED | GitHub tree and file API | 2026-12-19 | `48abede09effda94745e6d29ab465b87abb9507b` |
| WP2-CI-01 | Registry hardening tests and compileall pass on final branch head | VERIFIED | GitHub Actions run #50454800612 | 2026-12-19 06:32 UTC | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/actions/runs/50454800612 |
| WP2-CI-02 | Registry Core + SQLite: 20 tests pass | VERIFIED | GitHub Actions job 155680899381 | 2026-12-19 06:32 UTC | run #50454800612 |
| WP2-CI-03 | Read-only Discovery: 9 tests pass | VERIFIED | GitHub Actions job 155680899127 | 2026-12-19 06:32 UTC | run #50454800612 |

## Verification
- Commands/checks: `python -m unittest discover -s tests/registry_core -v`; `python -m unittest discover -s tests/discovery -v`; `python -m compileall -q integrations tests`
- Exit codes: Registry tests 0; compileall 0; discovery tests 0
- Environment: GitHub Actions, Python 3.12
- Reviewer: Pending

## Rollback / recovery
- Revert the dedicated PR or individual commits. No database migration is destructive; schema version 0 is bootstrapped to 1 with `CREATE TABLE IF NOT EXISTS`.

## Final report
- Result: VERIFY — implementation and focused CI complete; PR review pending
- Commit / PR: `5fcdda26b9453cfd2656d659db0e2d3dee8b4404`; PR #15 https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/pull/15
- Changed paths: `.github/workflows/m2.1-registry-hardening.yml`, `integrations/registry_core/`, `integrations/discovery/read_only.py`, `tests/registry_core/`, `tests/discovery/`, `tasks/ROADMAP.md`, this task record
- Tests: Registry 20 PASS; Discovery 9 PASS; compileall PASS
- Limitations: No local host/runtime verification.
- Follow-up: Independent review before merging.
