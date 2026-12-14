# UNIVERSAL-AI-TEAM Roadmap

Status: proposed baseline. Items are not complete until evidence is linked.

## Phase 0 — Governance foundation
- [x] Create central repository and initial governance structure.
- [x] Add project/model/host inventory snapshots from 2026-12-14.
- [x] Add AI Manifest and mandatory agent entry instructions.
- [x] Define evidence standard and agent handoff protocol.
- [x] Define control-plane target architecture.
- [x] Define product vision and system architecture.
- [x] Publish common instructions for all AI bots and runtime integration contract.
- [x] Create integration registry and profile template.
- [x] Inspect OpenCode 1.19.6 tagged source for global/project/configured instruction loading and shared primary/subagent prompt assembly.
- [x] Add version-specific integration guide, non-applied config/bootstrap examples, and fresh-session/child-agent test protocol under integrations/opencode/.
- [ ] Verify actual OpenCode agents consume the central instructions on the owner host.

## Phase 1 — Knowledge completeness
- [ ] Complete project-specific context packs and verified integration profiles.
- [ ] Decide canonical task backend and define machine-readable task/approval/evidence schemas.
- [ ] Register every active project, repository, branch, worktree and environment.
- [ ] Record project instructions, build/test commands and deployment boundaries.
- [ ] Inventory host OS, hardware, storage, network, containers, services, backups and restore evidence.
- [ ] Verify exact model IDs, tool support, costs and real API-call status.
- [ ] Define data classification and access boundaries per project.
- [ ] Create project runbook and ADR indexes.
- [ ] Add freshness, owner, source and verification status to operational records.

## Phase 2 — Task and evidence operations
- [ ] Define task IDs, state transitions and owner approval records.
- [ ] Decide GitHub Issues versus repository task files as canonical tracking.
- [ ] Create task/evidence templates.
- [ ] Add stale-evidence detection and HOLD behavior.
- [ ] Define independent QA and release gates.

## Phase 3 — Local runtime integration
- [ ] Reconcile OpenCode executable, config, models and agents.
- [ ] Select and document supervised service lifecycle.
- [ ] Implement read-only health/status adapter.
- [ ] Validate API auth, bind address and network exposure.
- [ ] Add logs, restart policy, resource limits and safe stop.
- [ ] Verify runtime consumes central manifest and project instructions.

## Phase 4 — Telegram read-only control plane
- [ ] Preserve allowlist and private-chat enforcement.
- [ ] Add help, status, projects, models, agents and tasks commands.
- [ ] Add health freshness timestamps and source labels.
- [ ] Add audit log without secrets.
- [ ] Add rate limits, bounded retries and safe stop.
- [ ] Test read-only behavior end to end.

## Phase 5 — Approved task execution
- [ ] Implement task intake and plan preview.
- [ ] Implement exact-action approval with expiry and replay protection.
- [ ] Implement narrow allowlisted executor; no arbitrary shell.
- [ ] Implement idempotency, timeout, cancellation and audit trail.
- [ ] Add isolated workspaces and write-boundary enforcement.
- [ ] Add independent QA and evidence-backed closure.
- [ ] Run controlled tests with explicit owner approval.

## Phase 6 — Continuous knowledge maintenance
- [ ] Define scheduled inventory refresh with reviewable diffs.
- [ ] Detect stale model, service and project records.
- [ ] Produce summaries only from verified evidence.
- [ ] Add backup/restore verification and incident records.
- [ ] Establish periodic governance and permission review.

## Immediate next task
TASK-001 — Make the central manifest the actual agent entry point.

Objective: verify how OpenCode 1.19.6 loads repository-level AGENTS.md, global instructions and agent configuration; then propose the smallest safe integration so every agent reads AI_MANIFEST.md before work.

Permission: READ_ONLY research and local inspection. No config writes, service starts, installs or project modifications without separate owner approval.

Acceptance:
- Exact instruction-loading behavior is supported by version-matched evidence or reproduced locally.
- Effective instruction precedence is documented.
- A test proves a fresh session sees the central manifest.
- No secret values are collected.
- Any proposed write is presented for approval before execution.