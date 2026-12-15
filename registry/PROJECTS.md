# Project Registry

Подтверждённая инвентаризация локальной среды Kali Linux по результатам read-only проверок от 2026-12-14. Статус относится к локальной копии на момент проверки, а не гарантирует актуальность удалённого GitHub после этой даты.

| Project ID | Local path / worktree | Git repository | Branch / HEAD | State | Notes |
|---|---|---|---|---|---|
| rusturisto-c1 | `/root/RUSTURISTO-C1` | https://github.com/qwertymarketolog-lab/RUSTURISTO.git | `work/c1-improved-2026-12-12` / `ca35466` | clean; tracks matching origin branch | Основной проект РУСТУРИСТО. |
| jamp-main-worktree | `/root/JAMP-dashboard-run` | shared repository for JAMP | `fix/frontend-reproducible-build` / `c52e3f4` | clean at inspection | Основной Git worktree; common Git dir for sibling worktrees. |
| jamp-arena-test-src | `/root/jamp-arena-test-src` | https://github.com/qwertymarketolog-lab/JAMP.git | detached HEAD / `4f4e851` | clean; HEAD equals observed `origin/main` | Linked worktree; do not switch branch or remove without checking shared worktree state. |
| jamp-pr626-src | `/root/jamp-pr626-src` | shared repository at `/root/JAMP-dashboard-run` | detached HEAD / `ebf4f0b` | worktree exists; status not independently checked | Linked worktree; inspect before use. |
| ai-team-local | `/root/AI-TEAM` | none detected | n/a | local tooling directory | Contains `LLM-INVENTORY.md` and `rusturisto-telegram-control/bot.py`; not a Git repository at inspection. |
| universal-ai-team | `/root/UNIVERSAL-AI-TEAM` | https://github.com/qwertymarketolog-lab/UNIVERSAL-AI-TEAM.git | `main` / `77aa15f` | clean; tracks `origin/main` | This central governance repository. |
| bonusfera | локальная копия не подтверждена | https://github.com/qwertymarketolog-lab/BONUSFERA | `main` / `cf4a99e` (начальный коммит; последующие документы добавлены отдельными коммитами) | remote repository populated; public | БОНУСФЕРА — экосистема скидок, рублёвых и балльных вознаграждений, QR-подтверждения, кошелька дисконтных карт и розыгрышей. Статус: проектирование/демо; только синтетические данные. |

## Confirmed JAMP worktree topology

The Git common directory for `/root/jamp-arena-test-src` resolves to `/root/JAMP-dashboard-run/.git/worktrees/jamp-arena-test-src`. The common repository reports three worktrees:

- `/root/JAMP-dashboard-run`: branch `fix/frontend-reproducible-build`, HEAD `c52e3f4`.
- `/root/jamp-arena-test-src`: detached HEAD `4f4e851`, matching the observed `origin/main`.
- `/root/jamp-pr626-src`: detached HEAD `ebf4f0b`; its working-tree cleanliness has not yet been independently verified.

The local `main` branch was observed at `c2c0198`, one commit behind `origin/main` at the time of inspection. Do not infer that it should be advanced: this is an observation, not an instruction.

## Registration and safety rules

- Treat linked worktrees as one shared Git repository with shared refs and objects.
- Before branch checkout, branch deletion, worktree removal, reset, rebase, merge or pull, inspect every linked worktree and obtain explicit approval.
- Do not run concurrent agents against the same branch/worktree unless write boundaries are explicitly coordinated.
- Do not infer that a directory without its own `.git` directory is outside Git; inspect `git rev-parse --git-dir` and `git worktree list`.
- Keep secrets, tokens, customer data and credential-bearing URLs out of this registry.
- Re-verify branch, HEAD and working-tree status before any write operation.

## Registration requirements

For each project record: stable project ID and human-readable name; canonical GitHub URL and default branch; local checkout path(s); purpose, owner and maintainers; environment classification; dependencies and runbooks; data classification and access boundaries; last verification timestamp and evidence.
