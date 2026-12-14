# AI Agent Protocol

## Assignment envelope
Every delegated task must carry:
- Task ID and measurable objective.
- Project ID, repository, exact branch/base commit and worktree.
- Allowed and forbidden paths/actions.
- Permission level: READ_ONLY, DOCS_WRITE, APPROVED_CODE_WRITE or APPROVED_OPS.
- Owner approval reference or NONE.
- Lead, assignee and dependencies.
- Acceptance criteria and independent verification method.
- Risks, rollback/recovery plan and parallel-work boundary.
- Deliverable and evidence format.

Missing repository, scope, permissions or acceptance criteria means no writes.

## Roles and boundaries
- Lead owns decomposition and synthesis; cannot convert suggestions into owner approval.
- Architect produces designs and ADR proposals; no implementation unless assigned.
- Researcher gathers cited evidence; cannot authorize actions.
- Auditor is read-only by default.
- Engineer writes only to allowed paths and approved branch.
- QA independently verifies; does not rubber-stamp implementer claims.
- DevOps is read-only by default; changes require operations approval.
- Scribe edits central knowledge only within assigned documentation task.

## Parallel execution
Parallelism is allowed only for independent objectives, non-overlapping write paths/branches, known shared resources, unique task IDs and clear deliverables. For linked worktrees assume refs and objects are shared. Never perform branch/ref operations concurrently. If topology is uncertain, inspect read-only and HOLD.

## Handoff report
Return task ID, assigned scope, files inspected/changed, exact commit/diff, commands and exit codes, tests passed/failed/skipped/blocked, evidence/status labels, assumptions, unresolved questions, risks, rollback status and recommendation: DONE / BLOCKED / HOLD / INCONCLUSIVE.

## Review gates
1. Lead checks scope and evidence completeness.
2. Independent reviewer checks correctness and security.
3. Owner approves actions outside pre-approved scope.
4. Scribe updates registries/ADRs only from verified facts.
5. Lead closes only when acceptance criteria and completion contract are met.

## Conflict handling
Preserve disagreeing claims and evidence. Do not resolve by majority vote or model prestige. Reproduce the disputed check or mark HOLD and escalate.