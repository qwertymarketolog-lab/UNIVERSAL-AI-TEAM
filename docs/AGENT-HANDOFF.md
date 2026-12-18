# UAT Agent Handoff Protocol
**Document ID:** UAT-DOC-013  
**Status:** PROPOSED BASELINE  
**Last updated:** 2026-12-18

## Goal
Transfer work between models, agents, and sessions without asking the owner to reconstruct project history.

## Mandatory startup pack
Every agent must load:
1. `PROJECT-CONTEXT.md`
2. `SYSTEM-STATE.md`
3. `UAT-TARGET-ARCHITECTURE.md`
4. `AI-TEAM-RULES.md`
5. `SAFETY-AND-TRUST.md`
6. `TASK-LEDGER.md`
7. relevant entries in `ARCHITECTURE-DECISION-RECORD.md`, `KNOWN-ISSUES.md`, and `AUDIT-REGISTRY.md`
8. the assigned task specification and relevant source files.

Then state only:
- task ID and assigned scope;
- applicable decisions/invariants;
- latest known state and its evidence date;
- exact next action;
- any genuinely missing information.

Do not ask the owner to repeat settled context.

## Handoff must include
```text
TASK ID:
CURRENT STATUS:
OBJECTIVE:
SCOPE COMPLETED:
FILES CREATED / CHANGED:
DECISIONS USED (ADR IDs):
AUDITS / EVIDENCE REUSED (Audit IDs):
COMMANDS AND EXIT CODES:
TESTS AND RESULTS:
RUNTIME STATE (if checked):
OPEN ISSUES:
DEPENDENCIES:
OWNER AUTHORIZATION STILL REQUIRED:
NEXT SAFE ACTION:
```

## Context update responsibilities
The task coordinator updates the ledger and handoff after material progress. The agent changing durable architecture updates the ADR register. Runtime operators update SYSTEM-STATE. QA/Auditor update AUDIT-REGISTRY and issue references.

## Missing or conflicting context
- Do not silently choose between conflicting records.
- Prefer explicit owner-approved ADR over informal notes.
- Prefer newer evidence only when it checks the same scope and has comparable or better quality.
- Record the conflict and continue independent safe work.
- Ask the owner only if the conflict changes authority, risk, cost, or architecture.

## Compact session bootstrap
Use this message for a new agent session:
> Continue the existing UAT project; do not redesign it from scratch. First load the Knowledge Core startup pack and assigned task. Reuse audits whose source state and scope still match. Do not repeat owner questions already answered in project documents. Preserve all existing work. Follow ADRs and safety rules. Work only within the assigned scope, update the task ledger and handoff with evidence, and report the next safe action. Never claim an action or verification that was not performed.

## Latest handoff — TASK-012 (2026-12-18)
```text
TASK ID: TASK-012
CURRENT STATUS: COMPLETE / CATALOG_VERIFIED (runtime HOLD)
OBJECTIVE: Verify 46/46 Seed ↔ OpenCode reconciliation, document verified state
SCOPE COMPLETED:
  - Verified: seed catalog 46 models, OpenCode provider 46 declared models, Seed↔OpenCode reconciliation PASS (SEED_COUNT=46, OPENCODE_COUNT=46, MISSING_COUNT=0, EXTRA_COUNT=0, DUPLICATE_OUTPUT_LINES=0).
  - Not verified: Provider runtime inference, dispatcher routing, AnyModel/WAF, paid inference.
FILES CREATED / CHANGED:
  - docs/SYSTEM-STATE.md (append TASK-012 summary, update state table)
  - docs/TASK-LEDGER.md (TASK-012 status COMPLETE / CATALOG_VERIFIED)
  - docs/KNOWN-ISSUES.md (UAT-ISS-001/002/011 RESOLVED; UAT-ISS-009 HOLD)
DECISIONS USED (ADR IDs): none new
AUDITS / EVIDENCE REUSED: UAT-AUD-20261218-003 (new), catalog-seed.json, opencode models output
COMMANDS AND EXIT CODES: none new (runtime verification pending owner)
TESTS AND RESULTS: integration suite 468 passed + 169 subtests (TASK-011); script execution verified
RUNTIME STATE (if checked):
  - Catalog discovery: COMPLETE / VERIFIED
  - Inference verification: NOT VERIFIED
  - Provider runtime readiness: HOLD
  - Dispatcher routing: NOT VERIFIED (integration tests passed; runtime path unverified)
OPEN ISSUES: UAT-ISS-003/004/005/008/009/010 remain; UAT-ISS-001/002/006/011 resolved; UAT-ISS-007 partially resolved
DEPENDENCIES: owner approval for Hub restart, global OpenCode config change, token provisioning, paid inference, AnyModel WAF resolution
OWNER AUTHORIZATION STILL REQUIRED: Hub restart (`bash scripts/activate-model-hub-46.sh`), global OpenCode config change (`bash scripts/connect-opencode-uatmodelhub.sh`), OpenCode restart, paid inference verification, AnyModel provider-side WAF resolution
NEXT SAFE ACTION: owner runs scripts + restarts OpenCode, then verifies runtime state (46 models visible, provider active)
```
