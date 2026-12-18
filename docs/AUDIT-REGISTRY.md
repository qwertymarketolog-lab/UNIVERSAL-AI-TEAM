# UAT Audit Registry
**Document ID:** UAT-DOC-012  
**Status:** INITIAL REGISTER  
**Last updated:** 2026-12-18

## Purpose
Prevent repeated full-project audits. This registry records what was checked, against which exact state, and whether the result is still reusable.

## Audit reuse rule
An audit is reusable only when its scope, source revision, relevant file fingerprints, environment assumptions, and acceptance criteria still match. A new session or model is not, by itself, a reason to repeat an audit.

## Re-audit triggers
Repeat only the affected scope when:
1. a relevant source file or dependency changes;
2. Git HEAD or relevant working-tree diff changes;
3. runtime process/configuration/provider state changes;
4. requirements or acceptance criteria change;
5. an incident or regression invalidates prior evidence;
6. the prior audit lacks sufficient reproducible evidence;
7. the evidence expires for a time-sensitive external condition (e.g. provider price/quota/availability).

Do not rerun unrelated suites merely because one component changed. Expand scope only along documented dependencies.

## Initial audit history
| Audit ID | Date | Scope | Evidence reported | Status / reuse |
|---|---|---|---|---|
| UAT-AUD-20261217-001 | 2026-12-17 | TASK-004 catalog and routing criteria | Prior report: targeted tests and independent review; historical details in project conversation | Historical; reuse only after source-state match |
| UAT-AUD-20261218-001 | 2026-12-18 | TASK-007/008, Hub, OpenCode, routing, Sleepytoken, Dashboard | Architect report: 129 tests passed, 53 subtests; runtime discrepancies documented | Reported, not independently reproduced here |
| UAT-AUD-20261218-002 | 2026-12-18 | TASK-009 document design | Knowledge Core package drafted; no local repo installation verified | Prepared; installation validation pending |
| UAT-AUD-20261218-003 | 2026-12-18 | TASK-011: Knowledge Core install + implementation files + targeted tests | 15 docs installed (0 conflicts); 219 targeted tests reproduced (36+52+90+41); single Dispatcher/Router confirmed; bridge/hydra do not call providers | Reusable for HEAD eb0e02e + untracked delta; runtime still HOLD |

## Audit record template
```markdown
### UAT-AUD-YYYYMMDD-NNN — Scope
- Trigger / reason:
- Auditor:
- Repository / branch / HEAD:
- Working-tree fingerprint or relevant changed paths:
- Environment assumptions:
- Requirements checked:
- Commands and exit codes:
- Results:
- Findings / issue IDs:
- Evidence locations:
- Reusable scope:
- Invalidated by:
- Next action:
```

## Evidence freshness
- Source-code facts: valid only for the inspected revision and relevant diff.
- Unit tests: valid for the exact test command, environment, and source state.
- Runtime observations: refresh after restart, config change, deployment, or material environment change.
- Provider pricing/quota/availability: refresh from authoritative provider evidence before a paid/live decision.
- Inference verification: applies only to the exact model, endpoint, credentials context, and tested request conditions.
