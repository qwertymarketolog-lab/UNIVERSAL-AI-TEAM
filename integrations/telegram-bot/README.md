# Telegram bot foundation

This is the repository baseline for the existing Kali Telegram/OpenCode bot.

## Current scope

- Private-chat and user/chat allowlist checks.
- Read-only OpenCode commands: `/health`, `/status`, `/models`, `/agents`, `/sessions`.
- `/whoami` access diagnostic.
- `/task` is hard-disabled and does not call an adapter.
- No shell execution, file editing, or task dispatch is implemented.

## Runtime configuration

The runtime reads the Telegram settings from `/root/.config/rusturisto/telegram.env`
by default. Keep that file outside Git and set its permissions to `600`.
Use `.env.example` only as a template. OpenCode Basic Auth is read separately
from `/root/.config/opencode/server.env`.

Required keys:

- `TELEGRAM_BOT_TOKEN`
- `ALLOWED_USER_IDS`
- `ALLOWED_CHAT_IDS`
- `ENABLE_TASK_COMMAND=false`

Allowlist values are comma-separated numeric Telegram IDs. Empty allowlists cause
startup to fail closed.

## Safety status

This is a baseline, not a completed Host Adapter integration. Staging commands
(`/new_session`, `/stage_explore`, `/stage_qa`, `/evidence`, `/report`,
`/abort`) are not implemented here. Do not enable production task execution.
