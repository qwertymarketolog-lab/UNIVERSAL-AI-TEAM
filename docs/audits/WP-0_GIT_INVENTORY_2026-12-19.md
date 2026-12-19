# WP-0 — Git graph inventory and migration map

- Date: 2026-12-19
- Repository: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`
- Mode: **READ-ONLY inventory**
- Report branch: `docs/decision-task013-integration-strategy-20261219`
- Target branch: `main`
- Source branch: `feat/task-013-autonomous-worker`
- No application code, existing refs, or pull requests were changed by this inventory.

## 1. Ref snapshot

| Ref | HEAD |
|---|---|
| `main` | `3ae15b946559ab1560e451232894557fe1923c60` |
| `feat/task-013-autonomous-worker` | `1ef3fc72cf18289eb690172e8a77d06dd1445de7` |
| `docs/universal-ai-lab-integration-registry-20261219` | `f57078848052e4ee13dca85298d28794de6fc842` |
| `feat/m1-integration-registry-core-20261219` | `7fb7b7c441d95aa496c3f060eba741126f8a206b` |
| `feat/m2-read-only-discovery-20261219` | `48abede09effda94745e6d29ab465b87abb9507b` |

The refs above were read from GitHub during this inventory. They are a point-in-time snapshot, not a guarantee that branches have not moved afterward.

## 2. Commit graph counts

GitHub commit-list pagination was read for the complete visible histories of `main` and `feat/task-013-autonomous-worker`, then commit SHAs were intersected.

| Measure | Count | Status |
|---|---:|---|
| Commits reachable from task-013 | 323 | VERIFIED |
| Commits reachable from main | 52 | VERIFIED |
| Shared commits in the two fetched histories | 42 | VERIFIED |
| task-013-only commits | 281 | VERIFIED |
| main-only commits | 10 | VERIFIED |

This reproduces the previously reported divergence: **task-013 is 281 commits ahead and main is 10 commits ahead** at the captured refs.

The report records shared-history counts, not a Git-computed merge-base SHA. The GitHub fetch interface did not expose a compare/merge-base response during this pass. Do not substitute the oldest shared commit or infer a merge-base SHA from commit dates.

## 3. Snapshot tree comparison

Recursive Git trees were compared by path and blob SHA.

| Measure | main | task-013 |
|---|---:|---:|
| Tracked file entries | 35 | 230 |

Relative to `main`, task-013 contains:
- **202 added paths**
- **7 paths absent/deleted**
- **3 common paths with different blob content**

Changed common paths:
- `AGENTS.md`
- `README.md`
- `registry/PROJECTS.md`

Deleted from task-013 relative to main:
- `docs/dashboard/UAT-COMMAND-CENTER-SPEC.md`
- `tasks/TASK-003-UAT-DASHBOARD-ARCHITECT.md`
- `tasks/TASK-004-UAT-UNIFIED-MODEL-CATALOG.md`
- `tasks/TASK-005-UAT-LIVE-INTEGRATION-VERIFICATION.md`
- `tasks/TASK-006-HYDRA-1-FLASH-INTEGRATION.md`
- `tasks/TASK-007-UAT-UNIFIED-CATALOG-RECONCILIATION.md`
- `tests/task-worker/test_profile_installer.py`

These are tree-level differences, not a semantic review of every deleted line. Deletion must not be copied into main without checking whether the content has been superseded or still carries requirements/evidence.

## 4. Functional migration map

The task-013-only paths form several separable work packages. The categories below are based on path inventory; they do not assert that the code is correct or production-ready.

| Package | Main paths present on task-013 | Migration treatment |
|---|---|---|
| Governance and architecture | `docs/agent-factory/**`, `docs/model-arena/**`, `governance/SUBAGENT_ORCHESTRATION.md`, `PROJECT_CONTEXT.md`, `team/ШЕСТЬ_КОМАНД_И_УРОВНИ.md` | Review as documentation/specification; reconcile canonical documents before code |
| Telegram control and task intake | `integrations/telegram-bot/**`, `tests/telegram-bot/**` | Separate PR; preserve current task-store schema and verify API/approval behavior |
| Host Adapter and project access | `integrations/host-adapter/**`, `tests/host-adapter/**` | Separate security-sensitive PR; review permissions, project isolation and secrets |
| OpenCode / teams / Dispatcher | `integrations/opencode/**`, `scripts/install_uat_team_profiles.py`, `tests/opencode/**` | Split profile policy, Dispatcher, Sleepytoken and team wiring into bounded PRs |
| Worker and shared execution contract | `integrations/task-worker/**`, `integrations/shared/execution_contracts.py`, `tests/task-worker/**`, `tests/shared/**` | Port after authorization, task identity and runner boundaries are independently verified |
| Memory Foundation | `integrations/memory_core/**`, `tests/test_memory_*.py` | Separate PR; harden idempotency, redaction, project ownership and context budgets before runtime hookup |
| Model Hub and routing | `integrations/model_hub/**`, `config/model-routing.json`, `config/dual-team-profiles.json`, `registry/catalog-seed.json` | Keep Model Hub as the single model-catalog owner; do not create a second catalog |
| Dashboard | `integrations/dashboard/**`, `tests/dashboard/**` | Audit existing implementation before deciding changes; dashboard is not present in main as this code package |
| Audit orchestrator / Hydra | `integrations/audit-orchestrator/**`, `integrations/hydra/**`, related tests | Independent optional packages; establish consumers/dependencies before migration |
| CI and operations | `.github/workflows/**`, `scripts/**`, service/env examples | Review workflow coverage and side effects; templates/scripts require safety review before any execution |

## 5. Shared-file and registry collision map

### Shared paths with divergent content
- `AGENTS.md`: task-013 adds the subagent orchestration instruction and points to `governance/SUBAGENT_ORCHESTRATION.md`. main lacks that line/file.
- `README.md`: task-013 adds the Agent Factory documentation entry.
- `registry/PROJECTS.md`: task-013 changes the registry model to machine-readable project records and historical inventory; main retains the older tabular registry format.

These are semantic conflicts, not necessarily textual merge conflicts. They require an owner-approved canonical resolution.

### TASK identifier collisions
- TASK-008: PR #8 has the earlier assignment; PR #12 adds `tasks/TASK-008-UNIVERSAL-AI-LAB-REGISTRY-M1.md`.
- TASK-009: PR #13 adds `tasks/TASK-009-UNIVERSAL-AI-LAB-READ-ONLY-DISCOVERY-M2.md`; task-013 tree also contains root files `TASK-009-INSTALLED.txt` and `TASK-009-CONFLICTS.txt`.

Do not register new tasks or rename these artifacts until a repository-wide task index and canonical renumbering plan exist.

## 6. Existing Registry PR stack

GitHub reports the following at inventory time:

| PR | State | Base → head | Commits | Files | GitHub mergeability |
|---|---|---|---:|---:|---|
| [#11](https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/pull/11) | open | `main` → `docs/universal-ai-lab-integration-registry-20261219` | 1 | 4 | clean |
| [#12](https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/pull/12) | open | PR #11 branch → `feat/m1-integration-registry-core-20261219` | 1 | 13 | clean |
| [#13](https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM/pull/13) | open | PR #12 branch → `feat/m2-read-only-discovery-20261219` | 1 | 7 | clean |

The stack order is #11 → #12 → #13. GitHub's `mergeable=true / mergeable_state=clean` is not a test result and does not mean the stacked PRs can be merged out of order.

Commit status endpoints for the three PR heads returned `pending` with `total_count=0` and no status contexts. This is **not CI PASS**. Workflow-run completeness and current CI health remain UNKNOWN.

PR file overlap with task-013 requires attention:
- #11 changes `README.md` and `tasks/ROADMAP.md`; task-013 independently changes `README.md` and contains its own roadmap.
- #12 changes `integrations/__init__.py` and `tasks/ROADMAP.md`; task-013 contains `integrations/__init__.py` and an independent implementation tree.
- #13 changes `tasks/ROADMAP.md` and adds the M2 discovery package; task-013 has no `integrations/discovery/` package in its tree.

No PR was merged, retargeted, edited, or closed during WP-0.

## 7. Recommended migration order

1. **Canonical baseline and task index:** resolve shared governance/docs and TASK-008/TASK-009 collisions. Preserve the existing main history and record the chosen canonical documents.
2. **CI/test reliability:** establish a trustworthy baseline before porting execution components; include Memory and profile tests.
3. **Security and data foundations:** review Host Adapter/project access, Memory Core hardening, task-store invariants and shared execution contracts as distinct PRs.
4. **Execution components:** port Telegram intake, Dispatcher/team profile wiring, Worker and Sleepytoken in dependency order; avoid combining unrelated subsystems.
5. **Model Hub integration:** reconcile Model Hub changes and catalog ownership; no duplicate model catalog.
6. **Dashboard:** audit `integrations/dashboard/` and its tests on the source branch, then port/extend after the required backend contracts are on main.
7. **Optional packages:** audit Hydra and audit-orchestrator independently; do not make them prerequisites without demonstrated consumers.

Each PR must identify exact source commits/files, acceptance tests, CI evidence, conflicts, and unresolved UNKNOWN items. Reconstruct bounded changes against the current main rather than merging the old task-013 tip.

## 8. Hold points and limitations

- No local clone, local working tree, Kali host, or dirty-state inspection was performed; this is a GitHub remote inventory only.
- No test suite was run in WP-0.
- No code was semantically reviewed in full; package labels are a path-based migration map.
- No merge-base SHA was established by GitHub's available fetch response.
- No CI PASS is established by empty/pending commit statuses.
- Dashboard maturity remains unverified.
- The live state of services and model inference remains outside this inventory.

**WP-0 result: PARTIALLY VERIFIED.** Branch refs, commit divergence counts, tree-level file deltas, PR stack metadata, and task-ID collisions are verified from GitHub responses. Semantic migration safety, local state, merge-base SHA, CI health, and runtime behavior remain UNKNOWN. Proceed to detailed package audits before creating implementation PRs.
