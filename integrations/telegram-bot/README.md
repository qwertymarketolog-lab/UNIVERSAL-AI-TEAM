# Telegram bot — task intake and control foundation

This is the repository implementation for the UNIVERSAL-AI-TEAM Telegram
control bot. Runtime inspection goes only through the Host Adapter signed
runtime routes; the bot has no direct OpenCode client or unsigned HTTP
fallback.

## Implemented in this branch

- Private-chat and user/chat allowlist checks with rate limiting for inline
  panel callbacks.
- Read-only runtime status, models, agents and sessions through the Host
  Adapter using HMAC-signed `adapter_request()` calls:
  `/runtime-health`, `/runtime-projects`, `/runtime-models`,
  `/runtime-agents`, `/runtime-sessions`.
- Explicit project selection from the central registry via `/projects` and
  `/project <project_id>`. There is no default or hardcoded project.
- Task intake through `/task`, ordinary private-chat messages, or the New Task
  panel action. Tasks are created only through the authenticated
  `UATTaskService` (`principal_provider` bound to the Telegram message) and are
  stored locally in SQLite.
- `/task` validates the selected project and prompt length, calls
  `UATTaskService.create_task()`, and leaves the task in `QUEUED`. It does not
  create a session, does not call OpenCode, and does not start execution.
- A route preview may be computed from the signed `/runtime-models` response
  and the existing `router.py` policy. If runtime models are unavailable, the
  bot reports that the route preview is unavailable.
- `/tasks` and `/task_result <id>` use authenticated `UATTaskService` read
  methods.
- `/worker` reports the latest safe local worker heartbeat metadata from the
  shared SQLite task database; it never exposes process environments or secrets.
- SQLite stores task ID, chat/user IDs, project directory, status, prompt,
  response and error. The database directory is created owner-only where
  supported and the database file is set to mode 0600.
- No arbitrary shell endpoint, mutation capability, or live execution backend
  is enabled by this bot.

## Safety status

- The Telegram service itself remains intake-only: `executor=None` and
  `UATTaskService.create_task()` records `QUEUED`. A separate optional local
  worker is implemented under `integrations/task-worker/`; it is not installed
  or enabled by this bot. It requires a verified per-project `worker_access`
  grant and refuses current unverified registry records.
- Registry projects are currently unverified/fail-closed. Existing registry
  records are `registered_unverified` and do not authorize runtime access.
  `HostAdapterPolicy` keeps authorization fail-closed: regular non-`.json`
  registry files are ignored, while symlinks, directories and special files
  fail closed. The registry JSON schema, `status`/`verification.status`, and
  `access.execution_enabled` remain authoritative. `list_projects()` and
  `find_project_dir()` are read-only, non-authorizing introspection helpers.
- `UAT_EXECUTION_ENABLED` defaults to `false` and is compatibility-only; the
  registry/schema remains authoritative and mutation is denied regardless of
  environment flags.
- Production execution is not enabled. The optional worker currently enforces
  explicit local worktree roots but does not yet consume registry execution
  authorization; keep it disabled until that policy integration is complete.

## Runtime configuration

The bot reads Telegram settings from `/root/.config/rusturisto/telegram.env`
by default (`RUSTURISTO_TELEGRAM_ENV` overrides the path). Keep env files
outside Git with permissions set to 600.

Required Telegram settings:
- `TELEGRAM_BOT_TOKEN`
- `ALLOWED_USER_IDS`
- `ALLOWED_CHAT_IDS`

Host Adapter and policy:
- `ADAPTER_URL` — local Host Adapter URL, default `http://127.0.0.1:8765`
- `ADAPTER_ENV_FILE` — file containing `ADAPTER_SECRET`, default
  `/root/.config/rusturisto/adapter.env`
- `ADAPTER_SECRET` — HMAC secret (read from `ADAPTER_ENV_FILE` or environment);
  must be at least 32 characters or signed calls are refused
- `UAT_REGISTRY_PATH` — project registry directory, default
  `<repo>/registry/projects`
- `UAT_ALLOWED_PATHS` — optional comma-separated operator containment roots
- `UAT_EXECUTION_ENABLED` — default `false`; compatibility-only, never enables
  mutation or bypasses registry checks
- `UAT_STRICT_CONTAINMENT` — default `true`

Task history:
- `TASK_DB_PATH` — local SQLite history, default
  `/root/.local/state/universal-ai-team/tasks.sqlite3`

The previous direct-OpenCode variables (`OPENCODE_URL`, `OPENCODE_ENV_FILE`,
`OPENCODE_TASK_PROJECT_DIR`, `TELEGRAM_TASK_AGENT`) are no longer used.

## User commands

- `/help` or `/start` — command overview.
- `/whoami` — show allowlisted user and chat IDs.
- `/health` or `/status` — Host Adapter/runtime status from signed runtime
  routes.
- `/models`, `/agents`, `/sessions` — read-only runtime inspection through the
  Host Adapter.
- `/projects` — list safe project metadata from the registry.
- `/project [project_id]` — show or select a project with a recorded local
  worktree; unknown or unavailable projects are refused.
- `/task <text>` — queue a task for the selected project via `UATTaskService`;
  execution is not started.
- `/task` — wait for the next message as task text.
- `/tasks` — list recent tasks in this chat through the authenticated service.
- `/task_result <task_id>` — retrieve a saved task result/status.
- `/worker` — show local worker heartbeat and current claimed task.
- `/new_session [label]` — create a test session via the Host Adapter for the
  selected project; asks for `/project <id>` when none is selected.
- `/stage_explore`, `/stage_qa`, `/report`, `/evidence`, `/abort` — existing
  Host Adapter session routes, still gated by Telegram authorization.
- `/panel` — inline panel for status, team catalogue, sessions, new task,
  designer, reports and QA screens. All runtime data uses signed Host Adapter
  routes.

## Team catalogue and routing preview

The inline panel exposes team-size screens for 3, 6, 9 and 12 logical roles.
Role IDs: `lead`, `coder`, `auditor`, `researcher`, `designer`, `manager`,
`architect`, `devops`, `security`, `marketing`, `analyst`, `content`.

The team catalogue is a UI/role registry only. It does not claim that all
agents exist, that model routing is configured, or that agents are coordinated.
Selecting a team-size screen does not trigger execution or change server
permissions.

`config/model-routing.json` defines the deterministic routing policy and
`router.py` classifies tasks and selects only candidates marked active in the
signed `/runtime-models` response. Paid Beget models are disabled by default
with no automatic paid fallback. Routing is a preview/recommendation only: it
does not dispatch Coder/Auditor/QA sessions or modify files.

## Limitations and deployment

- Telegram task intake is queue-only. The optional worker is a separate
  process and remains disabled until its registry authorization and host setup
  are verified.
- Registry projects are currently unverified/fail-closed.
- Task history is local to the host, not synchronized to GitHub or cloud.
- No changes are installed on the host by a GitHub branch update. Deployment,
  service restart, live Telegram tests and enabling any execution capability
  require separate explicit owner approval.

Tests: `tests/telegram-bot/` covers the bot migration, Host Adapter policy,
UAT task service, router and task store. Run
`python3 -m pytest -q tests/telegram-bot` on the target checkout before
deployment.
