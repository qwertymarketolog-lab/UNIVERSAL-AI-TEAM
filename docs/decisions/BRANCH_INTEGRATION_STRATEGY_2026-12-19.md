# Decision: task-013 integration strategy

- Date: 2026-12-19
- Repository: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
- Status: **OWNER DECISION RECORDED — implementation not started**
- Target branch: `main`
- Source branch: `feat/task-013-autonomous-worker`

## Decision

Adopt option **(a): integrate `feat/task-013-autonomous-worker` into `main` incrementally through separately reviewable pull requests**.

`main` remains the canonical target branch. `task-013` remains an intact source branch during the migration. Do not replace `main` with `task-013`, and do not merge the reported 281-commit divergence as one bulk change.

This decision authorizes recording the strategy only. It does **not** authorize merging branches, rewriting history, deleting branches, changing existing PRs, or modifying application code.

## Required sequence

1. **WP-0 — read-only inventory**
   - Re-check the current refs and merge base.
   - Enumerate commits unique to each side and group changes by functional area.
   - Map file overlaps, dependencies, existing PRs (#11–#13), and task-ID collisions.
   - Produce a migration matrix before creating implementation PRs.

2. **WP-1 — test and CI reliability**
   - Resolve the known Dispatcher test failure.
   - Align team-profile tests with the approved FREE-tier policy.
   - Add Memory Foundation and profile tests to CI.
   - Record actual workflow results; do not infer CI success from local tests.

3. **WP-2 — Memory Foundation hardening**
   - Address idempotency, secret redaction, project/task ownership validation, and context budgeting.
   - Preserve Memory Core as a separate component and retain its current database boundary unless a separately reviewed decision changes it.

4. **WP-3 — execution components**
   - Port Worker, Dispatcher, and Sleepytoken changes in small functional increments.
   - Require focused tests and explicit dependency mapping for every PR.

5. **WP-4 — identity and integration contracts**
   - Align Registry and Memory identifiers through explicit mappings/contracts.
   - Do not mechanically merge the independent `tasks` tables.
   - Keep Integration Registry, Memory Core, and Model Hub as separate sources of truth.

6. **WP-5 — Dashboard**
   - Audit the existing `dashboard/` implementation after the required components are available on the target line.
   - Extend the existing dashboard where appropriate; do not assume a rewrite is required.

## Integration guardrails

- Each migration PR must have a bounded scope, explicit source commits/files, acceptance criteria, and focused tests.
- Rebase or reconstruct changes against the then-current `main`; do not blindly merge the old branch tip.
- Resolve duplicate task identifiers before registering new tasks. Preserve the earlier TASK-008 assignment for PR #8 pending a repository-wide index; resolve the Registry TASK-008 and TASK-009 collisions through that index.
- Do not combine the Telegram Task Store and Sleepytoken Task Store schemas mechanically.
- Do not create a second model catalog; Model Hub remains the owner of model catalog data.
- Keep Registry and Memory databases separate; cross-database relationships use stable IDs and consistency checks.
- Keep `task-013` until all required changes have been migrated, reviewed, and verified.
- No production-readiness claim until the roadmap's readiness gates are met.

## Completion evidence

For each migration PR, record:
- source commit(s) and files included;
- conflicts and their resolution;
- focused test command and complete result;
- relevant CI workflow/run and status;
- independent review result;
- remaining UNKNOWN/INCONCLUSIVE items.

The migration is complete only when all required functionality has landed on `main`, the relevant CI is green, and the source branch has been reconciled against the final inventory.

## Explicitly not decided here

This decision does not settle:
- the single execution-contour choice (native OpenCode subagents, Dispatcher, or Worker);
- the final task-number index beyond the provisional TASK-008 precedence above;
- Auditor's FREE-only policy, default budget, or OpenCode version;
- the delivery mechanism for Memory context to the six teams;
- the live state of PRs/CI or local Kali services.

These require separate evidence and/or owner decisions.
