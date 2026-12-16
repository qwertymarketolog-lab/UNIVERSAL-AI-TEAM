# UAT Agent Factory — Architecture Decisions

> Status: Proposed decisions; none of the ADRs below is accepted until explicitly approved by the owner.

## ADR-001 — Build a platform core, not an OpenCode wrapper

**Proposal:** own orchestration, policy, context, workspace and verification contracts in UAT. OpenCode and future runtimes are replaceable adapters.

**Rationale:** prevents vendor/runtime lock-in and separates control authority from execution.

**Consequences:** adapter contracts and capability mapping are required; more initial engineering than a thin wrapper.

## ADR-002 — OpenCode is the initial Coder executor

**Proposal:** retain OpenCode as the first implementation target while evaluating OpenHands against the same adapter and verification contracts.

**Rationale:** continuity with current UAT workflows.

**Guardrail:** this is not a claim that the adapter is already implemented or that OpenCode is the only supported runtime.

## ADR-003 — Independent verification is mandatory

**Proposal:** Reviewer and QA are separate invocations with read-only candidate access; Coder cannot approve its own work.

**Rationale:** reduces self-confirmation and improves auditability.

## ADR-004 — Telegram is the initial owner interface

**Proposal:** integrate task status, approvals and notifications with the existing Telegram control plane; consider a web dashboard as a later view.

**Guardrail:** Telegram is not an unrestricted remote shell. Approvals are exact-action, target- and expiry-bound.

## ADR-005 — Incremental autonomy

**Proposal:** begin with bounded sequential workflows and expand to parallelism and autonomous loops only after measurable gate reliability.

**Rationale:** limits blast radius while validating core controls.

## ADR-006 — Evidence-bound completion

**Proposal:** task completion requires candidate-bound evidence, independent assessment and explicit owner acceptance where required. UNKNOWN is not PASS.

## ADR-007 — Learning is advisory for critical controls

**Proposal:** use outcomes to improve routing and workflow recommendations; never autonomously weaken policy, broaden permissions or increase budgets.

## Open decisions for Stage 0

1. Which existing UAT Core service owns canonical task state?
2. Which database and artifact store should be authoritative?
3. Which existing approval schema and Telegram confirmation flow can be reused?
4. Which exact OpenCode invocation contract is stable and supported?
5. What sandbox/isolation technology is available on the target host?
6. Which task classes qualify for autonomous writes in the MVP?
7. What retention and data-classification rules apply to provider-bound source code?
8. Which quality thresholds and minimum evidence are required before increasing autonomy?

All proposals remain subject to repository governance and explicit owner acceptance.
