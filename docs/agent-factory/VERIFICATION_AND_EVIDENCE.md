# Verification and Evidence

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Objective

Verification Gate decides whether a candidate change satisfies the task using independently assessed evidence. It does not trust agent self-reports.

## 2. Verification layers

1. Scope and policy: changed paths, actions, approvals and repository baseline.
2. Static checks: formatting, lint, type checks, schema validation and secret scanning.
3. Unit/integration tests: required deterministic test suites.
4. Build/runtime checks: build, startup and health checks where applicable.
5. Independent review: requirements, correctness, maintainability and regressions.
6. QA: reproduce acceptance criteria and critical user flows.
7. Security: threat model, data flow, permissions, dependencies and abuse cases.
8. Documentation: interfaces, runbooks, configuration and known limitations.
9. Evidence integrity: provenance, timestamps, hashes and candidate revision binding.

Required layers are selected by risk and change type; omitted layers must have a recorded rationale.

## 3. Verdicts

- PASS: all mandatory checks have current, valid evidence and no blocking findings.
- FAIL: a mandatory criterion failed or a confirmed blocking defect exists.
- UNKNOWN: required evidence is absent, stale, invalid or insufficient.
- BLOCKED: policy, dependency, quota or environment prevents verification.
- INCONCLUSIVE: executed checks did not resolve the criterion.

Only PASS can advance to READY_FOR_ACCEPTANCE. Owner acceptance remains a separate action.

## 4. Evidence record

Every evidence item records ID, task/run/job, candidate commit or artifact hash, check name/version, command/configuration, environment, start/end timestamps, exit status, raw artifact URI/hash, parser/version, interpretation, actor and provenance. Preserve raw output separately from summaries.

## 5. Review protocol

Reviewer receives original task, acceptance criteria, applicable architecture, diff and source context. It works read-only. Findings include stable ID, severity, exact location, impact, reproduction, evidence and closure criteria. Re-review must verify each finding against the new candidate revision.

## 6. QA protocol

QA maps every acceptance criterion to one or more reproducible checks. Results are PASS/FAIL/NOT_RUN/INCONCLUSIVE. Record fixtures, setup, environment, commands, output and candidate revision. A green test suite does not prove requirements not covered by tests.

## 7. Rework

Findings are assigned to a new Coder attempt. Preserve the prior candidate and report. After changes, rerun affected checks and all required regression gates. Retry and budget limits apply.

## 8. Evidence quality

A model narrative, screenshot without provenance, test name without output, or hash without source does not establish correctness. Evidence must be bound to the exact candidate revision. Stale or mismatched evidence is invalid.

## 9. Acceptance package

Provide task summary, candidate revision/diff, changed paths, findings and dispositions, test matrix, security result, evidence index, costs, residual risks, open decisions and explicit approval requirements.

## 10. No-fake-PASS rule

Missing, inaccessible, unexecuted or ambiguous checks are UNKNOWN/NOT_RUN. Never convert them to PASS because an agent says the result is probably correct.
