# AI Control Plane — Target Architecture

Purpose: define how the central repository, local OpenCode runtime, Telegram bot and project repositories fit together. This is a target design, not a claim that components are deployed.

## Components
| Component | Responsibility | Authority |
|---|---|---|
| UNIVERSAL-AI-TEAM | Policies, registries, tasks, decisions and runbooks | Governance source |
| OpenCode runtime | Model sessions, tools and agent execution | Configured/approved permissions only |
| Telegram bot | Intake, status, approval prompts and reports | No unrestricted shell |
| Local host adapter | Narrow, auditable host operations | Explicit allowlist only |
| Project repositories | Source, tests and project-specific instructions | Their own controls |
| Evidence store | Raw logs/artifacts and derived reports | Append-oriented; secrets excluded |

## Control flow
1. User submits request.
2. Intake creates task ID and record.
3. Lead reads manifest and project context.
4. Lead returns scope, risks, model/cost plan and acceptance criteria.
5. Owner approves exact actions where required.
6. Executor validates approval, expiry, target and permissions.
7. Agents execute within isolated boundaries.
8. QA independently verifies intended commit/environment.
9. Evidence and outcome are recorded; registries/ADRs updated from verified facts.
10. User receives report and references.

## Approval binding
Approval binds task ID, exact action/arguments, target host/repository/branch/path/service, risk, side effects/cost, recovery plan, approver, timestamp, expiry and one-time nonce/replay protection. Any change to action, arguments, target, risk or scope invalidates approval. Silence or unrelated prior approval is never consent.

## Required controls
- Telegram user/chat allowlists and private-chat enforcement.
- No secrets in Git, bot output, logs or model context.
- Separate read-only and mutating capabilities.
- Explicit allowlisted actions; no arbitrary shell by default.
- Strong local authentication and loopback-only binding unless threat-modelled.
- Rate limits, idempotency, bounded retries and replay protection.
- Durable audit: actor, task, action, target, approval, result and evidence.
- Timeouts, cancellation and safe-stop.
- Least privilege and isolated execution where feasible.
- No automatic access to all project directories merely because process runs as root.
- Independent QA, cost ceilings and stop conditions.

## Operational states
NOT_CONFIGURED → CONFIGURING → READY_READ_ONLY → APPROVAL_REQUIRED → EXECUTING → VERIFYING → COMPLETE.
Any failed health check, missing evidence, invalid approval or policy conflict transitions to HOLD. Never fail open.

## Current observations (2026-12-14; time-bound)
- OpenCode binary found at /root/.opencode/bin/opencode; terminal reported version 1.19.6.
- CLI help showed opencode web --hostname 127.0.0.1 --port 4096 as a supported invocation.
- At latest check, no listener was available on 127.0.0.1:4096; health request failed to connect.
- Telegram bot source exists at /root/AI-TEAM/rusturisto-telegram-control/bot.py; earlier process check found no bot process.
- Source review found status/inventory commands and disabled /task handler. This is source-review evidence, not proof of runtime behavior.
- No matching OpenCode/Rusturisto/Telegram system or user service unit was found in inspected service listings.
- OpenCode path is added to /root/.zshrc but was absent from PATH in the inspected shell.

These observations must be rechecked before operations. No service was started or modified by this document.

## Deployment gates
1. Review current bot source and OpenCode API contract.
2. Decide service manager and lifecycle.
3. Define host adapter allowlist and filesystem boundaries.
4. Implement approval binding, expiry and replay protection.
5. Implement durable audit and idempotency.
6. Add unit, integration and security tests.
7. Test read-only mode first.
8. Obtain owner approval for each mutating capability.
9. Run controlled end-to-end test and preserve evidence.

## Non-goals
This design does not create remote shell, grant unrestricted root, alter existing projects, expose OpenCode to LAN/Tailscale/public interfaces or store credentials in Git.