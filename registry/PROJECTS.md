# Project Registry

## Machine-readable registry

Canonical metadata lives in [`projects/`](projects/README.md), one JSON record per project, validated against [`schemas/project.schema.json`](schemas/project.schema.json).

- [RUSTURISTO](projects/rusturisto.json) — `registered_unverified`.
- [BONUSFERA](projects/bonusfera.json) — `registered_unverified`.

Both records are descriptive only. Schema version 1 fixes `execution_enabled` to false, permits only read-only operation names, and treats an empty `allowed_paths` list as deny-all. Host Adapter enforcement is not part of this phase.

## Historical local inventory snapshot

The following inventory was collected on 2026-12-14. It describes local observations at that time, not current host state.

| Project ID | Local path / worktree | Git repository | Branch / HEAD | State | Notes |
|---|---|---|---|---|---|
| rusturisto-c1 | `/root/RUSTURISTO-C1` | https://github.com/qwertymarketolog-lab/RUSTURISTO.git | `work/c1-improved-2026-12-12` / `ca35466` | clean at inspection | Historical local inventory; current state unverified. |
| jamp-main-worktree | `/root/JAMP-dashboard-run` | shared repository for JAMP | `fix/frontend-reproducible-build` / `c52e3f4` | clean at inspection | Main JAMP worktree; not in the current two-project registry. |
| jamp-arena-test-src | `/root/jamp-arena-test-src` | https://github.com/qwertymarketolog-lab/JAMP.git | detached HEAD / `4f4e851` | clean at inspection | Linked worktree; historical state only. |
| jamp-pr626-src | `/root/jamp-pr626-src` | shared repository at `/root/JAMP-dashboard-run` | detached HEAD / `ebf4f0b` | not independently checked | Linked worktree; historical state only. |
| ai-team-local | `/root/AI-TEAM` | none detected | n/a | local tooling directory | Historical local inventory; not a registered project repository. |
| universal-ai-team | `/root/UNIVERSAL-AI-TEAM` | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM.git | `main` / `77aa15f` | clean at inspection | Central governance repository. |

## Registration and safety rules

- Treat linked worktrees as one shared Git repository with shared refs and objects.
- Inspect all linked worktrees before branch/worktree/ref operations.
- Keep secrets, tokens, customer data and credential-bearing URLs out of this registry.
- Re-verify repository, branch, HEAD and local worktree before runtime enablement.
- Missing or stale local paths block enablement; never guess.

## Required metadata

Every record has fields for stable project ID, display name, purpose, owner, maintainers, environment, dependencies, runbooks, data classification, canonical GitHub repository, allowed branches, local worktrees, path/operation policy, agent roles, model IDs, status and verification evidence. Unknown values remain null/empty or `unknown` until confirmed.
