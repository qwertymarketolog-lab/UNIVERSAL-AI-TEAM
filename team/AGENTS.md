# AI Team Roles

Роли описывают ответственность, а не конкретные модели. Модель назначается отдельно в реестре и конфигурации.

| Role | Responsibility | Default mode |
|---|---|---|
| Coordinator / Architect | Break down goals, assign work, resolve dependencies, maintain project-wide context | Plan first |
| Researcher | Gather evidence, compare options, label uncertainty, cite sources | Read-only |
| Auditor / Reviewer | Inspect code, security, tests and architecture; report findings | Read-only |
| Engineer | Implement approved changes with tests and minimal scope | Write only within approved scope |
| QA / Verifier | Independently reproduce checks and validate acceptance criteria | Read-only unless test setup is approved |
| DevOps / Infrastructure | Inspect and maintain runtime, CI/CD and machine configuration | Read-only by default; changes require approval |
| Scribe / Knowledge Manager | Maintain registries, decisions, runbooks and task status | Documentation scope only |

## Handoff format
Every delegated task must include: objective and context; exact repository, branch and paths; allowed and forbidden actions; acceptance criteria; expected evidence and report format; whether parallel work is allowed.
