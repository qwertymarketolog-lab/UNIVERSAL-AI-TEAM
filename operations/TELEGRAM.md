# Telegram Operations

## Goal
Telegram may become the conversational control plane for status, task intake, approvals and reports. It is not automatically an unrestricted remote shell.

## Planned command groups
- Status: service health, project status, active tasks.
- Inventory: registered projects, agents and approved models.
- Work intake: create task, show plan, request review.
- Approvals: present exact action, target, risk and rollback before requesting confirmation.
- Reports: audit results, test evidence, cost summaries.

## Security requirements
- Allowlist authorized Telegram user IDs and chat IDs.
- Keep bot tokens in protected environment files or a secret manager; never in Git.
- Do not accept commands from unknown chats.
- Separate read-only commands from mutating commands.
- Require explicit confirmation for writes, shell execution, deployment, deletion, permission changes and spending.
- Log actor, timestamp, target, action, approval and outcome without logging secrets.
- Rate-limit commands and provide a safe stop mechanism.

## Status
Design only. No bot behavior or existing Telegram configuration is changed by this document.
