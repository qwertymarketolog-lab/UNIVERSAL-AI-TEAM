# Hybrid GitHub + OpenCode — Implementation Roadmap

Status: staged proposal. A phase is complete only when linked evidence exists.

## Phase 0 — Baseline
- Confirm repository, default branch, existing governance and protected paths.
- Pin an immutable source commit SHA for the first audit.
- Inventory GitHub branches and the actual OpenCode/Telegram integration points.

## Phase 1 — Protocol and policy guard
- Define independent first-pass audit protocol and JSON schemas.
- Implement a fail-closed policy guard with an empty default model allowlist.
- Test unknown models, unknown pricing, unapproved parent/child tasks, paid inference and paid fallback.
- Require green CI and independent review.

## Phase 2 — GitHub adapter
- Implement bounded read/write operations for audit records on approved branches only.
- Bind every run, report and task to repository, branch and full commit SHA.
- Validate schemas, add idempotency and optimistic concurrency.
- GitHub Actions receive contents:read only and no provider secrets.

## Phase 3 — Local OpenCode adapter
- Use only the owner's local repository and isolated worktrees.
- Keep OpenCode loopback-only; no public exposure.
- Enforce exact task approval, base SHA, path allowlist, timeout and output bounds.
- Check parent and every child dispatch immediately before execution.
- No automatic shell execution from model output and no --auto.

## Phase 4 — Claude and Sol adapters
- Verify provider identity, exact model IDs, pricing and data-retention terms before enabling.
- Keep adapters disabled and allowlists empty by default.
- Run independent first-pass audits against the same SHA.
- Paid calls require separate explicit approval for exact model, task and spend.

## Phase 5 — Consolidation
- Preserve source report IDs, provenance and disagreements.
- Do not upgrade model assertions to VERIFIED without primary evidence.
- Require human resolution for unresolved critical/high findings.

## Phase 6 — Approval-bound implementation
- Create bounded task records from owner-approved findings.
- Use isolated branches/worktrees and exact file allowlists.
- Separate Coder, QA and Auditor responsibilities.
- Failed or skipped checks block acceptance.

## Phase 7 — End-to-end validation
- Complete a synthetic cycle with fixture reports and mocked APIs.
- Prove unknown model, price, task, child task, SHA or path fails closed.
- Only then propose a separately approved local dry-run.

## Explicit exclusions
No paid inference, balance top-up, automatic paid fallback, Telegram changes, /opt/universal-ai-team changes, global OpenCode config changes, service restart, merge to main or deployment.