# UAT Architecture Decision Record
**Document ID:** UAT-DOC-009  
**Status:** REGISTER — reconstructed decisions and proposals are explicitly distinguished  
**Last updated:** 2026-12-18

## 1. Record status vocabulary
- **CONFIRMED-HISTORICAL:** explicitly established in prior project instructions/reports; verify current implementation before assuming runtime state.
- **PROPOSED:** recommendation not yet approved by owner.
- **APPROVED:** owner explicitly approved the decision; record date and evidence.
- **SUPERSEDED:** replaced by a later ADR; retain history.
- **REJECTED:** considered and declined.

## 2. Decision register

### UAT-ADR-001 — One Dispatcher as the sole execution path
- Status: CONFIRMED-HISTORICAL
- Decision: `integrations/opencode/dispatcher.py` is the intended single execution mechanism for UAT tasks.
- Rationale: prevent provider bypasses, duplicate execution semantics, and inconsistent policy enforcement.
- Consequence: Sleepytoken and future orchestration must delegate to this Dispatcher.
- Evidence: repeated project architecture instructions and prior code/test reports.
- Revalidation: verify current runtime call paths before declaring live enforcement.

### UAT-ADR-002 — One Provider Policy admission gate
- Status: CONFIRMED-HISTORICAL
- Decision: `integrations/opencode/provider_policy.py` is the shared admission gate.
- Rationale: centralize eligibility, pricing, availability, and authorization checks.
- Consequence: no agent or adapter may bypass the gate.
- Evidence: prior architecture descriptions and offline test reports.

### UAT-ADR-003 — One UAT Model Hub and OpenAI-compatible Gateway
- Status: CONFIRMED-HISTORICAL
- Decision: Model Hub owns unified catalog/gateway integration; OpenCode is intended to connect through it.
- Rationale: one catalog and consistent model discovery.
- Consequence: distinguish seed roster, persisted store, gateway response, OpenCode visibility, and verified inference.

### UAT-ADR-004 — Fail closed for unknown cost, quota, and availability
- Status: CONFIRMED-HISTORICAL
- Decision: UNKNOWN must not be interpreted as FREE or AVAILABLE; no automatic paid fallback.
- Rationale: prevent unexpected spend and unsafe execution.
- Consequence: unknown candidates are held/denied until authoritative evidence exists.

### UAT-ADR-005 — Preserve team profiles and Auditor mapping
- Status: CONFIRMED-HISTORICAL
- Decision: preserve UAT-FREE-5, UAT-BEGET-6, existing role mappings, and Auditor `opencode/nemotron-3.5-lightning-free`.
- Rationale: prevent regressions in established team policy.
- Consequence: changes require a new owner-approved ADR.

### UAT-ADR-006 — AnyModel Cloudflare 1010 is not to be bypassed
- Status: CONFIRMED-HISTORICAL
- Decision: do not spoof browser signatures, rotate IPs, proxy, or otherwise evade Cloudflare/WAF.
- Rationale: respect provider access controls.
- Consequence: AnyModel sync remains HOLD pending provider-side resolution.

### UAT-ADR-007 — Sleepytoken delegates through UAT Adapter and Dispatcher
- Status: CONFIRMED-HISTORICAL
- Decision: Sleepytoken must not invoke providers directly.
- Rationale: preserve a single policy and execution path.
- Consequence: bridge/CLI work must call the existing adapter, which delegates to Dispatcher.

### UAT-ADR-008 — Hydra is an optional coordination extension, not a second core
- Status: PROPOSED
- Decision: if Hydra is the intended product and passes research, integrate above existing orchestration/Dispatcher boundaries.
- Rationale: avoid duplicate Router, Dispatcher, or queue.
- Consequence: no installation or implementation until product identity, source, licence, and architecture are verified.

### UAT-ADR-009 — Establish a Markdown-first Knowledge Core
- Status: PROPOSED — TASK-009
- Decision: use version-controlled Markdown as the first durable project knowledge layer.
- Rationale: low operational complexity, human-readable, diffable, portable, and easy for new agents to load.
- Consequence: defer database/API automation until a demonstrated need and separate ADR.

### UAT-ADR-010 — Human–AI Cooperation Charter
- Status: PROPOSED — TASK-009
- Decision: human retains purpose and authority; agents must preserve context, state uncertainty, and prove completion.
- Rationale: reduce repeated explanation, false completion claims, and uncontrolled autonomy.
- Consequence: apply agent context recovery and evidence rules across tasks.

## 3. Proposal ID scheme
- Decisions: `UAT-ADR-NNN`
- Proposals: `UAT-PROP-NNN`
- Issues: `UAT-ISS-NNN`
- Tasks: `TASK-NNN`
- Changes: `UAT-CHG-YYYYMMDD-NNN`

## 4. New ADR template
```markdown
### UAT-ADR-NNN — Short title
- Status: PROPOSED | APPROVED | REJECTED | SUPERSEDED
- Date:
- Owner:
- Context:
- Decision:
- Alternatives:
- Rationale:
- Consequences:
- Risks:
- Rollback:
- Dependencies:
- Evidence:
- Supersedes:
```

## 5. Initial proposal register
- `UAT-PROP-001`: Introduce UAT Knowledge Core as mandatory context source for all agents.
- `UAT-PROP-002`: Introduce UAT Orchestrator coordination layer without a second Dispatcher.
- `UAT-PROP-003`: Introduce task/dependency ledger with evidence-based lifecycle.
- `UAT-PROP-004`: Introduce complexity budget and periodic removal of obsolete components.
All four remain proposals until explicitly approved.
