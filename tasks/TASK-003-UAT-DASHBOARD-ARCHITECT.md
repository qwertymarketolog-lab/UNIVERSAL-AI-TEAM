# TASK-003 — UAT AI Command Center: Architect Handoff

Status: **READY FOR ARCHITECT TRIAGE**
Priority: High
Owner: Repository owner
Canonical specification: [docs/dashboard/UAT-COMMAND-CENTER-SPEC.md](../docs/dashboard/UAT-COMMAND-CENTER-SPEC.md)
Canonical governance: [AI_MANIFEST.md](../AI_MANIFEST.md), [AGENTS.md](../AGENTS.md)
Target local repository: `~/UNIVERSAL-AI-TEAM-INTEGRATION`
Remote GitHub mapping for the target implementation repository: **UNKNOWN — do not assume it is this governance repository**.

## Objective

Turn the owner-approved UAT AI Command Center specification into a repository-aware, testable implementation plan for the existing UAT Dashboard. The approved product includes 16 modules in five zones, a simplified futuristic command-center interface, a persistent Dark/Light theme switch, Russian/English localization with extensibility, and full-control visibility over the existing UAT infrastructure.

The linked product specification is authoritative for product scope and acceptance criteria. Read it completely before planning.

## Assignment to Architect

### Phase A — mandatory repository and implementation audit (READ-ONLY)

1. Read the local repository's `AGENTS.md` and applicable project instructions.
2. Record current branch, HEAD, worktree state (staged, unstaged, untracked) and relevant paths. Preserve all existing changes.
3. Inspect the existing Dashboard frontend, `integrations/dashboard/management.py`, `integrations/dashboard/management_server.py`, Model Hub APIs, current tests and available UI assets/dependencies.
4. Map each of the 16 specified modules to:
   - existing backend endpoint/data source;
   - existing frontend implementation, if any;
   - missing API/data contract;
   - verification/test coverage;
   - honest status: IMPLEMENTED, PARTIAL, MISSING, UNKNOWN.
5. Verify the current Dashboard routes and API behavior from source and tests. Do not claim live runtime status without fresh evidence.
6. Identify how theme preference and locale preference can be persisted safely. Do not modify global OpenCode configuration or user-level files.
7. Identify whether the current frontend stack supports responsive layout, accessibility, localization resources and automated UI tests. Do not install dependencies.

### Phase B — architecture and implementation plan (NO CODE WRITES)

Produce one plan, in dependency order, containing:
- proposed frontend structure and navigation for all 16 modules / five zones;
- component/design-token strategy for Dark and Light themes;
- RU/EN translation resource structure and language selector behavior;
- exact API/data contracts needed per module;
- mapping to existing UAT components, explicitly preserving the single Model Hub, single Dispatcher, existing provider policy and Sleepytoken adapter;
- security and permission boundaries for every mutating action;
- implementation stages, exact files expected to change, dependencies and write boundaries;
- test plan and acceptance evidence for each stage;
- risks, blockers and decisions that require owner approval.

### Phase C — handoff

Return:
1. Repository baseline (branch, HEAD, dirty state).
2. Module coverage matrix for all 16 modules.
3. Proposed frontend/backend architecture.
4. Ordered implementation plan with bounded file ownership.
5. Test and verification matrix.
6. Blockers and explicit owner decisions required.

Do not start implementation in this task. Wait for the owner's approval of the plan and exact write scope.

## Non-negotiable constraints

- This task is READ-ONLY / PLAN ONLY. No code, config, dependency, service or global user-file changes.
- No Git mutations: no checkout, reset, clean, stash, commit, push, merge or branch creation.
- Do not overwrite, remove or reformat existing dirty work.
- Do not create a second Model Hub, Router, Dispatcher, Sleepytoken queue or parallel task system.
- Frontend must call the existing Dashboard Management API; it must never call providers directly.
- Keep OpenCode, AnyModel and Beget as three independent routes.
- Preserve FREE-5 (L1-L5), BEGET-6 (L1-L6), existing role/model mappings and Auditor `opencode/nemotron-3.5-lightning-free`.
- Unknown price/quota/availability remains fail-closed. No automatic paid fallback.
- No paid inference or benchmark calls.
- Never display, request, print, copy or commit credentials, tokens or secrets.
- Do not expose local services beyond loopback or change authentication/network settings.
- Do not represent planned, mocked or unverified features as operational.
- All visible controls in the eventual UI must have real, permission-checked behavior; no decorative/inert buttons.

## Completion criteria

This assignment is complete only when the Architect returns all Phase C deliverables with source paths and reproducible read-only evidence. No implementation is authorized by this task record.
