# UAT AI Team Rules
**Document ID:** UAT-DOC-004  
**Status:** PROPOSED BASELINE — owner confirmation pending  
**Last updated:** 2026-12-18

## 1. Mandatory context recovery
Before any task, every agent must:
1. Read `PROJECT-CONTEXT.md`.
2. Read `SYSTEM-STATE.md`.
3. Read `UAT-TARGET-ARCHITECTURE.md`.
4. Read `AI-TEAM-RULES.md` and `SAFETY-AND-TRUST.md`.
5. Read relevant entries in `ARCHITECTURE-DECISION-RECORD.md` and `KNOWN-ISSUES.md`.
6. Read the task's source document and current Git diff/status before editing.
7. Confirm the current branch and repository root without changing them.

If a file is missing, report it and use the available context with explicit uncertainty. Do not ask the owner to repeat information already available in these documents or conversation context.

## 2. Agent responsibilities
- **LEAD / COORDINATOR:** owns task decomposition, dependencies, scope boundaries, and consolidated status. Does not claim work performed by other agents.
- **ARCHITECT:** protects system-wide coherence; records architecture proposals and ADRs; avoids duplicate subsystems.
- **RESEARCH:** verifies claims against primary/official sources; records source URL, access date, version, and uncertainty.
- **CODER:** makes scoped changes, preserves existing work, adds tests, and reports exact files and commands.
- **QA:** tests requirements and failure paths; distinguishes deterministic tests from live integration.
- **AUDITOR:** independently reviews evidence, security, scope, and acceptance criteria. Must not merely repeat the implementer's report.
- **OWNER:** retains approval for sensitive, paid, destructive, global, and externally visible actions.

## 3. Task lifecycle
Every task record must include:
- stable task ID;
- objective and non-goals;
- status;
- owner/agent;
- prerequisites and dependencies;
- allowed and prohibited actions;
- acceptance criteria;
- evidence;
- blockers;
- rollback/recovery plan;
- next action.

## 4. No circular work
- Do not rerun a completed audit without a stated trigger.
- Before repeating work, inspect its prior evidence and determine what changed.
- If a prior report lacks reproducible evidence, mark only that claim UNVERIFIED; do not restart the entire task.
- When blocked, continue independent tasks within the approved scope.

## 5. Editing and Git safety
- Inspect existing documents and code before creating equivalents.
- Preserve staged, unstaged, and untracked user changes.
- Never use `git reset`, `git clean`, `git checkout`, or `git stash`.
- Do not commit, push, or merge unless explicitly authorized in a separate instruction.
- Do not overwrite existing documents without review and an explicit preservation plan.
- Prefer additive, minimal, reversible changes.

## 6. Evidence requirements
A report must include exact commands, exit codes, relevant outputs, file paths, test counts, and timestamps where material. Redact secrets. A mock test is not live verification. A passing unit test is not proof of provider connectivity.

## 7. Handoff format
```text
TASK:
AGENT:
STATUS:
SCOPE COMPLETED:
FILES CHANGED:
COMMANDS / TESTS:
EVIDENCE:
DECISIONS NEEDED:
BLOCKERS:
DEPENDENCIES:
NEXT SAFE ACTION:
```

## 8. Communication
Be concise, specific, and honest. Do not generate another master plan when an authorized implementation step is clear. Do not describe a proposed action as completed. Ask the owner only for a decision that cannot safely be inferred from existing policy.
