# ADR-0011: Hybrid GitHub + OpenCode Audit Control Plane

- Status: Proposed
- Date: 2026-12-16
- Scope: central UNIVERSAL-AI-TEAM repository and supervised Kali execution

## Context
The project needs independent multi-model audits, durable evidence, approval-bound implementation and local OpenCode execution. A free parent model can still invoke a paid child model. Model-generated reports are untrusted data and must not become executable instructions.

## Decision
Adopt a hybrid control/evidence architecture:
- GitHub stores immutable audit inputs, reports, task approvals, evidence and PR history.
- A bounded orchestrator validates state and binds all work to a full commit SHA.
- Claude and Sol perform independent read-only first-pass audits against the same SHA.
- GPT-6 consolidates reports while preserving attribution and disagreements.
- OpenCode on Kali executes only separately approved bounded tasks in isolated worktrees.
- Coder, QA and Auditor have separate responsibilities.
- Merge, deploy, spending and host changes remain explicit owner decisions.

## Security decisions
- Fail closed for unknown model IDs, unknown pricing and unapproved tasks.
- Explicit free-model allowlist defaults to empty.
- Parent and child tasks require independent checks.
- Paid inference and automatic paid fallback remain disabled.
- GitHub Actions receive contents:read only and no provider secrets.
- Model, report and issue content is data, never an instruction source for automatic execution.

## Consequences
- More setup and validation are required before live operation.
- The architecture supports auditable provenance and bounded permissions.
- A policy helper alone is not enforcement; all execution paths must integrate it and pass bypass tests.
- This decision does not authorize paid calls, local host mutation, merge or deployment.

## Alternatives considered
- OpenCode-only control plane: rejected as the sole authority because durable independent evidence and approval tracking would be weaker.
- GitHub-only execution: rejected because GitHub does not itself execute tasks inside the local Kali environment.
- Direct model-to-model chain without an orchestrator: rejected because it lacks enforceable state, scope, provenance and cost gates.