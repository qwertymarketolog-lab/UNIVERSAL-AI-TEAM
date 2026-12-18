---
# Subagent Orchestration — Autonomous Lead → Coder → Reviewer Loop

Operating contract for autonomous subagent teamwork in UNIVERSAL-AI-TEAM.
Uses the existing native OpenCode subagent mechanism. Do not create a second dispatcher.

## Mandatory workflow

1. Lead accepts a task and selects one executor (Coder).
2. Lead launches exactly one Coder.
3. Lead waits for the Coder to actually finish and receive its report; a queued/pending run is never treated as complete.
4. Lead verifies the report: diff, changed paths, tests, and adherence to the approved scope.
5. Only after step 4 does Lead launch the independent Reviewer.
6. Reviewer works strictly read-only and never edits code or fixes its own findings.
7. Lead waits for the Reviewer result.
8. On findings, Lead returns them to the Coder with status `NEEDS_REVISION`; the Reviewer does not self-fix.
9. After the fixes, Lead launches a fresh independent Reviewer.
10. Loop until an independent `PASS`, or `HOLD`, `BLOCKED`, or `BLOCKED_QUOTA`.
11. After every stage, save a durable checkpoint: task_id, role, provider/model, Git HEAD, Git status, changed files, test results, Reviewer findings, decisions, next action, timestamp. Persist it, not only in model context.
12. Coder and Reviewer never run in parallel; never start Reviewer before the Coder has finished.
13. Paid models and automatic paid fallback are forbidden without explicit owner approval.
14. Do not bypass permissions, approvals, allowlists, quotas or any other access restriction.
15. On model or Lead change, a new agent MUST read the root AGENTS.md and this contract first.

## Boundaries

- Use only the native OpenCode subagent mechanism; add no second dispatcher.
- Do not change the UAT architecture for interface convenience; do not reconfigure the OpenCode TUI.
- Do not claim the HTTP dispatcher or Host Adapter are implemented/verified unless confirmed by current evidence.
- Subagent orchestration (Lead-driven) is distinct from TUI keyboard navigation (Ctrl+X / View Subagents); the latter is manual client UX and is not a task-execution mechanism.

## Evidence

Follow governance/EVIDENCE_STANDARD.md. A verdict without a raw artifact is not VERIFIED. Independent review requires fresh evidence.
