# AI Integrations Registry

Only list integrations with their actual status and evidence. Planned does not mean operational.

| Integration ID | Runtime | Intended role | Status | Permission | Last verified | Evidence |
|---|---|---|---|---|---|---|
| opencode-local | OpenCode 1.19.6 | Local agent runtime | CONFIGURED_UNVERIFIED | READ_ONLY baseline | 2026-12-14 | Version reported by owner terminal; exact v1.19.6 source inspected; runtime instruction inheritance tests not run. See integrations/opencode/ |
| rusturisto-telegram-bot | Telegram bot source | Primary owner-facing phone interface; read-only first | SOURCE_REVIEWED_NOT_RUNNING | Read-only source commands; task execution disabled in reviewed source | 2026-12-14 | Historical source review at /root/AI-TEAM/rusturisto-telegram-control/bot.py and earlier process/service checks. Must re-verify current host state before implementation. |
| external-bots | To be selected | Additional workers | NOT_REGISTERED | NONE | UNKNOWN | No integration evidence |

## Operating direction

Telegram on the owner's phone is the primary user interface. The bot, local host adapter and OpenCode runtime operate on Kali. Termux is not required for the planned control workflow. This is an accepted architecture direction, not proof that the bot or host adapter is currently running.

## Status vocabulary

- PROPOSED: design only.
- CONFIGURED_UNVERIFIED: configuration/source exists; end-to-end behavior not proven.
- SOURCE_REVIEWED_NOT_RUNNING: source inspected; no runtime proof.
- READY_READ_ONLY: end-to-end read-only workflow independently tested.
- APPROVAL_REQUIRED: mutating capability exists but requires owner approval.
- ACTIVE_VERIFIED: current evidence proves intended operation.
- DISABLED: deliberately disabled.
- BLOCKED / HOLD: unresolved issue prevents safe use.

Each integration must have a completed integrations/INTEGRATION_PROFILE_TEMPLATE.md profile before enabling it.
