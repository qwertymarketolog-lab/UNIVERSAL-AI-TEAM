# Telegram bot — task intake and control foundation

This is the repository implementation for the Kali Telegram/OpenCode bot.

## Implemented in this branch

- Private-chat and user/chat allowlist checks.
- Read-only OpenCode status, models, agents and session commands.
- Any ordinary private-chat message, /task [text], or the New Task panel action submits a request to the configured OpenCode planning agent.
- The task is bound to the fixed OPENCODE_TASK_PROJECT_DIR working directory.
- The bot creates an OpenCode session, sends the task in PLAN ONLY mode and returns the model response to Telegram.
- SQLite stores task ID, chat/user IDs, project directory, OpenCode session ID, status, prompt, response and error.
- /tasks lists recent tasks; /task_result <id> retrieves the saved response.
- The SQLite directory is created with owner-only permissions where supported; the database file is set to mode 0600.
- No arbitrary shell endpoint or Host Adapter mutation capability is added.

## Runtime configuration

The bot reads Telegram settings from /root/.config/rusturisto/telegram.env by default.
OpenCode Basic Auth is read separately from /root/.config/opencode/server.env.
Keep both files outside Git and set permissions to 600.

Required:
- TELEGRAM_BOT_TOKEN
- ALLOWED_USER_IDS
- ALLOWED_CHAT_IDS

Task intake:
- OPENCODE_TASK_PROJECT_DIR — one explicitly allowed project directory; defaults to /root/UNIVERSAL-AI-TEAM-staging.
- TELEGRAM_TASK_AGENT — OpenCode agent name; defaults to plan so the first slice is planning-only.
- TASK_DB_PATH — local SQLite history; defaults to /root/.local/state/universal-ai-team/tasks.sqlite3.
- OPENCODE_ENV_FILE — Basic Auth file for the local OpenCode server.

## User commands

- Send an ordinary message — submit it as a task.
- /task — enter task text on the next message.
- /task <text> — submit immediately.
- /tasks — list the latest ten tasks in this private chat.
- /task_result <task_id> — resend a saved response.
- /panel → New Task — same task intake flow.

The bot responds synchronously while OpenCode works. This first slice routes to the OpenCode plan agent, not yet to a multi-agent Lead/Coder/Auditor/QA orchestrator. Long tasks can delay processing of other Telegram updates; a durable background worker/queue is a later phase.

## Safety and limitations

- This implementation is PLAN ONLY. It instructs the OpenCode plan agent not to modify files or run mutating operations. The host's OpenCode permission framework remains the actual security boundary and must be verified before deployment.
- It does not dispatch Coder/Auditor/QA as a coordinated multi-agent workflow yet.
- Task history is local to the Kali host, not synchronized to GitHub or cloud.
- No changes are installed on Kali by a GitHub branch update. Deployment, service restart and live Telegram tests require separate owner approval.

## Team catalogue and Telegram controls

The inline panel exposes team-size screens for 3, 6, 9 and 12 logical roles.
Commands:
- `/team` or `/team12` — show the 12-role catalogue.
- `/team3`, `/team6`, `/team9`, `/team12` — show the selected team composition.
- `/role <role_id>` — show a role description (for example `/role coder`).
- `/agents` — show agents actually returned by the local OpenCode API.
- `/models` — show models actually returned by the local OpenCode provider API.

Role IDs: `lead`, `coder`, `auditor`, `researcher`, `designer`, `manager`,
`architect`, `devops`, `security`, `marketing`, `analyst`, `content`.

Important: the team catalogue is a UI/role registry only. It does not claim that
all 12 OpenCode agents exist, that model routing is configured, or that agents
are already coordinated. Task intake remains PLAN ONLY and continues to use
the configured planning agent until a separately implemented and verified
multi-agent dispatcher is added. Selecting a team-size screen does not trigger
execution or change server permissions.


## Automatic task routing — implemented in branch, runtime unverified

- `config/model-routing.json` is the machine-readable routing policy for six levels and 12 roles.
- `integrations/telegram-bot/router.py` classifies task risk/complexity, adds domain-specific roles, and selects only candidates marked `active` by the local OpenCode `/provider` response.
- Paid Beget models are disabled by default in the policy. There is no automatic paid fallback.
- `/task` and ordinary private-chat task intake now calculate a route and include it in the Lead planning prompt and saved Telegram response.
- The Lead is instructed to refine the proposed team and produce a handoff plan, but must not claim specialists have actually been launched.

**Important boundary:** this is automatic *planning-time routing*, not yet multi-agent execution. The bot still sends one PLAN ONLY request to the configured OpenCode planning agent. No Coder/Auditor/QA child sessions are dispatched by this change; no files are modified by task intake. The Host Adapter remains unchanged.

Tests: `tests/telegram-bot/test_router.py` covers risk escalation, role selection, active-model filtering, paid-model exclusion and HOLD behavior. Run with the repository's Telegram-bot test command on the target checkout before deployment.
