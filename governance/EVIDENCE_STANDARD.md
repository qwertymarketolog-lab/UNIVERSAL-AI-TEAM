# Evidence and Verification Standard

## Finding statuses
| Status | Meaning |
|---|---|
| VERIFIED | Directly reproduced with current primary evidence |
| INFERRED | Evidence supports an interpretation but does not prove it |
| UNVERIFIED | Reported, stale or not independently checked |
| UNKNOWN | Evidence unavailable or not collected |
| INCONCLUSIVE | Check ran but did not resolve the question |
| HOLD | Decision/action paused due to missing, stale or conflicting evidence |

## Evidence record
For each material finding capture:
- Evidence ID and task ID.
- Project and exact target (repository, branch, commit, path, host or service).
- Status and claim.
- Source/tool and safe reproduction steps.
- Timestamp with timezone.
- Raw artifact location or immutable reference.
- Parser/analysis version, if applicable.
- Limitations, missing evidence and reviewer.

Never store secrets or sensitive raw payloads in this repository.

## Verification rules
1. Prefer primary evidence: Git commit/object, test output, API response, service manager state or raw execution artifact.
2. Capture current state immediately before consequential actions.
3. Identify exact target and environment.
4. A passing test verifies only behavior covered by that test.
5. Model-generated explanation is not independent verification.
6. Independent QA must use fresh evidence and reproduce acceptance criteria.
7. Preserve failure output; do not silently retry until green.
8. Record retries, skipped checks and blockers.
9. Hashes establish byte identity only, not correctness, authorship or truth.
10. Missing logs/files do not prove an event never happened.

## Execution evidence chain
For execution systems, preserve:
Run → Job → raw artifact → parser and version → derived verdict.
All links must identify the same execution. A verdict without raw artifact is not VERIFIED. Parser changes require re-derivation while preserving prior results.

## Git evidence
Record remote URL without embedded credentials, branch, full commit SHA, working-tree state, diff/PR, commands/checks, exit status and test environment. For linked worktrees, record common Git directory and relevant worktree paths before branch/ref operations.

## Report template
Finding:
Status:
Target:
Observed at:
Evidence:
Reproduction:
What this proves:
What this does not prove:
Risks / conflicts:
Decision:
Next evidence required:

## Release gate
No deployment, merge or destructive action may be approved solely from an AI summary. Require owner authorization, exact target, independent checks, recovery plan and current evidence.