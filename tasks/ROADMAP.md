# UNIVERSAL-AI-TEAM Roadmap

Status: accepted direction with staged implementation. Items are not complete until evidence is linked.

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
- [x] Record Telegram-first owner-interface decision (ADR-0010).
- [x] Record independent UNIVERSAL AI LAB dashboard and adapter-registry architecture baseline (ADR-0011).

## Phase 1 — Host and Telegram read-only foundation
- [ ] Recheck Kali host reachability and current bot source, process and service state.
- [ ] Recheck OpenCode executable/version, API listener and current agent/model configuration without exposing secrets.
- [ ] Verify Telegram private-chat and user allowlists; preserve token secrecy.
- [ ] Decide and document supervised bot lifecycle; do not start or install services without approval.
- [ ] Validate read-only commands end to end: help, status, projects, models, agents and sessions/tasks where supported.
- [ ] Include health freshness, source labels and safe error states.
- [ ] Add a secret-free audit log, rate limits, bounded retries and safe stop.
- [ ] Prove the bot can reach only the intended local adapter/API.

## Phase 2 — Shared knowledge and task intake
- [ ] Make the central manifest the actual agent entry point and prove fresh-session plus child-agent instruction loading.
- [ ] Define canonical task backend and machine-readable task/approval/evidence schemas.
- [ ] Connect Telegram task intake to the canonical task backend; do not create a parallel task database.
- [ ] Resolve project context by registered project ID and verify repository/branch/worktree before execution.
- [ ] Return a plan preview with scope, agents, model/cost plan, risks and acceptance criteria.

## Phase 3 — Approval-bound execution
- [ ] Implement exact-action approval with expiry, one-time nonce and replay protection.
- [ ] Implement a narrow allowlisted host adapter; no arbitrary shell and no unrestricted root.
- [ ] Add isolated workspaces, write-boundary enforcement, idempotency, timeout and cancellation.
- [ ] Add independent QA, evidence-backed closure and Telegram reports.
- [ ] Run controlled tests only after explicit owner approval of each mutating capability.

## Phase 4 — Knowledge completeness and continuous maintenance
- [ ] Complete project-specific context packs and verified integration profiles.
- [ ] Register every active project, repository, branch, worktree and environment.
- [ ] Record project instructions, build/test commands and deployment boundaries.
- [ ] Inventory host OS, hardware, storage, network, containers, services, backups and restore evidence.
- [ ] Verify exact model IDs, tool support, costs and real API-call status.
- [ ] Define data classification and access boundaries per project.
- [ ] Create project runbook and ADR indexes.
- [ ] Add freshness, owner, source and verification status to operational records.
- [ ] Define scheduled inventory refresh with reviewable diffs, stale-evidence detection and periodic governance review.

## Phase 5 — UNIVERSAL AI LAB dashboard and integration registry
- [x] Implement registry schemas, persistence, explicit adapter loader, operation journal and guarded state machine (M1; TASK-008; 11 focused tests passed).
- [x] Implement read-only discovery of installed applications, local runtimes and configured endpoints (M2 code; TASK-009; 18 isolated tests passed; live Kali inventory pending).
- [ ] Harden Registry after M2 (M2.1; TASK-010): health-check failure semantics, atomic discovery, adapter ownership, explicit PATH `not_found`, and private/versioned WAL SQLite.
- [ ] Verify and implement first adapters for local model runtime, Hermes and OpenCode (M3).
- [ ] Build one dashboard with Unified AI LAB, Benchmark + Agent Lab and AI Development Team presets (M4).
- [ ] Add scoped permissions, approval flow, secret broker and isolated execution service (M5).
- [ ] Integrate Code_zamery through a sandboxed benchmark adapter and evidence-backed result pipeline (M6).
- [ ] Add MCP/tool registry, per-agent tool/model assignments and repository workflows (M7).

## Phone workflow decision

The owner's phone uses the Telegram app as the primary interface. **Termux setup and package installation are not part of the required path.** The bot, local adapter and OpenCode runtime are hosted on Kali; the host must be online for live execution. Termux may be considered later only for a separately justified mobile-local use case.

## Immediate next task

TASK-002 — Re-verify the existing Kali Telegram bot and OpenCode runtime, read-only.

Objective: establish the current host-side baseline before changing code or services.

Permission: READ_ONLY inspection only. No package installation, config writes, token display, bot/service start, network exposure or project modifications.

Acceptance:
- Current bot source path, version/hash and relevant command handlers recorded without secrets.
- Current bot process/service state checked.
- Telegram allowlist/private-chat controls inspected without printing IDs or tokens.
- OpenCode version, listener/bind address and agent/model inventory checked without printing credentials.
- Findings classified with timestamp and evidence; unresolved items remain UNKNOWN/HOLD.
- Proposed implementation diff and required approvals presented before any host write.
