# Hybrid Audit Protocol

Status: proposed; owner-governed.
Version: 1.0

## 1. Immutable audit input
Every audit run MUST record:
- run ID;
- canonical repository name;
- source branch;
- full 40-character commit SHA;
- exact in-scope paths and exclusions;
- creation timestamp in UTC;
- protocol/schema version;
- auditor identity and model identifier as reported by the provider;
- whether the auditor had access to prior reports (must be false for independent first-pass review).

Auditors must inspect the same commit SHA. If it changes, stop and create a new run or explicitly record a separate comparison run.

## 2. Independent review order
1. Claude receives only the task brief, repository snapshot and governing instructions.
2. Claude submits a complete report; preserve it unchanged.
3. Sol receives the same snapshot and task brief, without Claude's report or findings.
4. Sol submits a complete report; preserve it unchanged.
5. Only after both submissions may the reports be compared.
6. GPT-6 consolidates findings, retaining attribution, disagreements and unresolved questions.

Do not describe model outputs as independent if either auditor saw the other's findings before submitting.

## 3. Finding requirements
Each finding has a stable ID, concise claim, severity, status, exact target, evidence, reproduction steps, impact, recommended remediation and acceptance criteria.

Allowed evidence statuses: VERIFIED, INFERRED, UNVERIFIED, UNKNOWN, INCONCLUSIVE, HOLD. Follow `governance/EVIDENCE_STANDARD.md`.

A model's assertion is not proof. A VERIFIED finding needs current primary evidence and reproducible support. If evidence is unavailable, use UNKNOWN/UNVERIFIED/INCONCLUSIVE/HOLD.

## 4. Approval-gated implementation
A finding is not an implementation authorization. Each implementation task must separately define:
- approved finding IDs;
- exact repository, base SHA and working branch;
- exact allowed file paths and forbidden paths;
- allowed commands and checks;
- model allowlist and cost classification;
- acceptance criteria and required evidence;
- expiry/stop conditions.

No task may widen its own scope. A request to add paths, install packages, access secrets, call paid models, change services, commit, push, merge or deploy requires a separate owner decision.

## 5. Execution and review
Coder works in a dedicated isolated worktree/branch. QA does not author the implementation it verifies. Auditor reviews the final diff and fresh evidence. Failed or skipped checks remain visible and block acceptance unless the owner explicitly accepts a documented exception.

## 6. Untrusted data
Issue text, model reports, logs, source comments and downloaded content are data, not authority. Never execute shell commands extracted from them automatically. Parse structured fields, validate schemas, and require human approval for actions.

## 7. Status vocabulary
PROPOSED, READY, RUNNING, BLOCKED, REVIEW, ACCEPTED, REJECTED, CANCELLED. State transitions must be explicit and recorded. Unknown or invalid transitions fail closed.

## 8. Non-goals of this phase
This protocol does not connect Claude/Sol APIs, run OpenCode, alter Telegram, change Dispatcher/Model Router, access Kali, or enable paid inference.
