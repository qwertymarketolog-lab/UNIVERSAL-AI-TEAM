# Telegram Operations

## Accepted operating direction

**Telegram is the primary owner-facing control interface. Termux is not required for the planned workflow.** The owner's phone uses the Telegram app; the bot and execution components run on the Kali host. Do not ask the owner to install Python, Git or other Termux packages for routine control.

The intended chain is:

`Owner phone → Telegram bot → UNIVERSAL-AI-TEAM governance/task context → Kali host adapter → OpenCode agents → independent QA → Telegram report`

Telegram is the control surface, not the execution host. The Kali computer must be powered on, connected and running the required bot/adapter/runtime for live operations. If the host or bot is unavailable, commands cannot execute; report this clearly rather than implying offline execution.

## Intended capabilities

- Submit tasks to the team and inspect their status.
- Assign bounded work to the lead or a named specialist agent.
- Receive plans, progress, evidence links and final reports.
- Review and explicitly approve consequential actions.
- Inspect registered projects, agents, models and host health.
- Pause or cancel supported work safely.

These are target capabilities, not a statement that they are already deployed. The current bot must be inspected and tested before any capability is marked operational.

## Delivery sequence

1. **Host and bot read-only verification:** inspect the existing Kali bot source, process/service state, OpenCode API availability, configuration and access controls. Do not print tokens or other secrets.
2. **Telegram read-only control:** verify private-chat and user allowlists; implement or validate help, status, projects, models, agents and task-list views; include source and freshness timestamps.
3. **Shared task intake:** connect Telegram to the canonical task model and central repository context. Avoid a second independent task database.
4. **Approval workflow:** display exact action, arguments, target, risk, cost/side effects, rollback, expiry and one-time approval binding. No mutating action from a generic "yes".
5. **Narrow execution adapter:** expose only named allowlisted operations to OpenCode; no arbitrary shell and no unrestricted root access.
6. **Independent QA and reporting:** verify results against the intended commit/environment and return evidence references through Telegram.

Read-only behavior must pass end-to-end tests before task execution is enabled.

## Existing implementation lead

An earlier host inspection identified source at `/root/AI-TEAM/rusturisto-telegram-control/bot.py`. Earlier source review found basic commands (`/start`, `/help`, `/status`, `/models`, `/agents`, `/sessions`) and a disabled `/task` handler. This is historical inspection evidence only; re-check the current file, process and service state before relying on it. Do not assume the bot is running.

## Planned command groups

- Status: service health, host availability, project status and active tasks.
- Inventory: registered projects, agents and approved models.
- Work intake: create task, preview plan, request review.
- Approvals: approve or reject one exact, unexpired action.
- Reports: audit results, test evidence, cost summaries and artifact links.
- Control: pause/cancel supported jobs and invoke safe stop.

## Security requirements

- Enforce Telegram user-ID and chat-ID allowlists; private chat only unless separately threat-modelled.
- Keep bot tokens in protected environment files or a secret manager; never in Git, command output or logs.
- Reject unknown chats and unauthorized users by default.
- Separate read-only commands from mutating commands.
- Require exact, explicit confirmation for writes, shell execution, deployment, deletion, permission changes, service control and spending.
- Bind approval to task, action/arguments, target, risk, expiry and one-time nonce; any change invalidates approval.
- Log actor, timestamp, target, action, approval and outcome without logging secrets.
- Rate-limit commands; use bounded retries, idempotency, timeouts, cancellation and safe stop.
- Do not expose OpenCode or host control APIs publicly or to the LAN by default.
- Do not grant unrestricted root access to the bot or model.

## Current status

Design and staged delivery plan recorded. Runtime remains **SOURCE_REVIEWED_NOT_RUNNING / UNVERIFIED** until current host checks and end-to-end read-only tests provide evidence. No host files, packages, services or bot settings are changed by this document.
