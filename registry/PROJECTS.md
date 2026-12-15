# Project Registry

## Machine-readable registry

Canonical project metadata for future Host Adapter integration lives in
[`projects/`](projects/README.md), with one record per project validated
against [`schemas/project.schema.json`](schemas/project.schema.json).

Current records:
- [RUSTURISTO](projects/rusturisto.json) — `registered_unverified`.
- [BONUSFERA](projects/bonusfera.json) — `registered_unverified`.

These records are descriptive only. Runtime access remains disabled
(`execution_enabled: false`) until a separately approved Adapter phase
implements and verifies project/path/operation enforcement.

## Historical local inventory snapshot

The following inventory was collected on 2026-12-14. It describes local
observations at that time and is not a current host-state assertion.

| Project ID | Local path / worktree | Git repository | Branch / HEAD | State | Notes |
|---|---|---|---|---|---|
| rusturisto-c1 | `/root/RUSTURISTO-C1` | https://github.com/qwertymarketolog-lab/RUSTURISTO.git | `work/c1-improved-2026-12-12` / `ca35466` | clean at inspection | Historical local inventory; current state unverified. |
| jamp-main-worktree | `/root/JAMP-dashboard-run` | shared repository for JAMP | `fix/frontend-reproducible-build` / `c52e3f4` | clean at inspection | Main JAMP worktree; not part of the current two-project runtime registry. |
| jamp-arena-test-src | `/root/jamp-arena-test-src` | https://github.com/qwertymarketolog-lab/JAMP.git | detached HEAD / `4f4e851` | clean at inspection | Linked worktree; historical state only. |
| jamp-pr626-src | `/root/jamp-pr626-src` | shared repository at `/root/JAMP-dashboard-run` | detached HEAD / `ebf4f0b` | not independently checked | Linked worktree; historical state only. |
| ai-team-local | `/root/AI-TEAM` | none detected | n/a | local tooling directory | Historical local inventory; not a registered project repository. |
| universal-ai-team | `/root/UNIVERSAL-AI-TEAM` | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM.git | `main` / `77aa15f` | clean at inspection | Central governance repository. |

## Registration and safety rules

- Treat linked worktrees as one shared Git repository with shared refs and objects.
- Before branch checkout, branch deletion, worktree removal, reset, rebase,
  merge or pull, inspect every linked worktree and obtain explicit approval.
- Keep secrets, tokens, customer data and credential-bearing URLs out of this registry.
- Re-verify branch, HEAD and working-tree status before any runtime enablement.
- A missing or stale local path is a blocker, not permission to guess.

## Registration requirements

Each project record must include a stable project ID and human-readable name;
canonical GitHub URL and allowed branch(es); local checkout path(s) when
verified; purpose, owner and maintainers; environment classification;
dependencies and runbooks; data classification and access boundaries; and
last verification timestamp/evidence. Fields not yet verified must remain
explicitly unverified rather than being inferred.
