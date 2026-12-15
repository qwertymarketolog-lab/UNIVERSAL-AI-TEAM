# Hybrid GitHub + OpenCode Audit Control Plane

Status: proposed implementation baseline; not deployed.
Branch: `feat/hybrid-audit-control-plane`.
Base: `main` at the commit recorded in the branch creation history.

## Purpose
GitHub is the durable control/evidence plane. OpenCode on the owner's Kali host is the supervised execution plane. No agent receives unrestricted authority.

## Components
- GitHub: immutable review inputs, task records, reports, approvals and PR history.
- Audit orchestrator: validates task state, binds work to an exact commit SHA, tracks handoffs and refuses unsafe transitions.
- Claude: first independent, read-only audit.
- Sol: second independent, read-only audit of the same SHA; must not see Claude's conclusions before submitting its own.
- GPT-6: consolidates both reports, preserves disagreements and labels evidence status.
- OpenCode on Kali: executes only owner-approved, bounded tasks.
- Coder / QA / Auditor: implementation, independent test reproduction and independent acceptance.

## Trust boundaries
GitHub does not execute code on Kali. GitHub Actions must not receive provider credentials. The local adapter must not execute commands or instructions embedded in model reports. Model output is untrusted data.

## Operating sequence
1. Create an audit run with repository, branch, full base SHA, scope and deny-list.
2. Give Claude a read-only snapshot at that SHA; persist its report.
3. Give Sol the same snapshot independently; persist its report before comparison.
4. Consolidate findings; retain source finding IDs and disagreements.
5. Obtain explicit owner approval for each implementation task.
6. Run a local OpenCode task in an isolated worktree with exact paths and a verified free-model allowlist.
7. QA reproduces acceptance checks; Auditor reviews diff and evidence independently.
8. Publish evidence/PR to GitHub. Merge, deployment, spending and host changes remain separate approvals.

## Current implementation status
- [x] Architecture and protocol baseline documented.
- [x] Initial fail-closed policy guard and unit tests added.
- [ ] GitHub adapter.
- [ ] OpenCode adapter.
- [ ] Independent model adapters.
- [ ] Consolidation pipeline.
- [ ] Isolated worktree execution and end-to-end tests.

A checked box means the artifact exists in this branch; it does not imply deployment or live integration.
