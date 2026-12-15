# OpenCode Task Dispatcher — implementation specification

Status: API discovery verified on owner host; dispatcher implementation NOT installed.
Target observed: OpenCode 1.19.6 at 127.0.0.1:4096.
Permission: read-only diagnostics only. No sessions created and no model calls made during discovery.

## 1. Verified host facts

On 2026-12-15 the owner ran authenticated GET requests and observed:
- GET /global/health -> HTTP 200, version 1.19.6, healthy=true.
- GET /project -> HTTP 200, three project records (global plus two project IDs).
- GET /agent -> HTTP 200, 13 agents:
  lead (primary), architect (all), auditor (subagent), build (subagent),
  coder (all), compaction (primary), designer (all), explore (subagent),
  general (subagent), plan (primary), qa (subagent), summary (primary), title (primary).
- GET /provider -> HTTP 200; provider catalog includes beget.
- Telegram bot source is /root/AI-TEAM/rusturisto-telegram-control/bot.py.
- That directory is not a Git repository; no .git directory was found under /root/AI-TEAM.
- Existing bot has private-chat and user allowlists, authenticated OpenCode GET helper, and /task is deliberately disabled.
- Existing bot polls Telegram and refuses to start if a webhook is configured.

These are owner-reported command results, not independently collected by this repository.

## 2. Existing agents to reuse

Do not create duplicate role agents before reviewing their live configuration.
Initial mapping:
- Lead/coordinator: lead
- Architecture: architect
- Implementation: coder (or build only when its tool permissions are explicitly suitable)
- Independent QA: qa
- Independent security/code audit: auditor
- UX: designer
- Read-only repository exploration: explore
- General research/decomposition: general

Agent availability is verified; effective permissions, model assignments, project directory and actual execution behavior are not yet verified.

## 3. Intended dispatch lifecycle

1. Telegram receives /task and validates the existing private-chat/user allowlist.
2. Intake creates a task ID and captures the user's request.
3. Lead returns a plan: project, exact repository/directory, complexity, role assignments, model/cost plan, allowed paths/actions, acceptance criteria and risks.
4. The bot sends a concise plan preview. No execution occurs before the owner confirms the exact plan.
5. Dispatcher creates a parent Lead session and bounded specialist child sessions.
6. Each assignment receives only the task envelope, relevant project instructions and minimum required context.
7. Specialists return structured handoff reports with evidence, changed paths, tests, blockers and limitations.
8. Lead integrates results.
9. QA gets an independent session and independently runs/reviews acceptance checks. Auditor receives a separate read-only session for applicable risk levels.
10. Lead closes only with evidence-backed status; Telegram receives task ID, sessions, changed paths, tests, QA/Audit verdicts and unresolved risks.

For simple read-only research, QA may be a lightweight review. For code changes, QA must be independent. For Expert/Strategic/Critical tasks, independent Audit is mandatory. Critical operations remain owner-controlled.

## 4. OpenCode API contract — validation still required

The live host has only been queried with GET. No POST route has yet been exercised.

Current OpenCode API documentation describes:
- POST /session with parentID to create a linked child session.
- POST /session/{sessionID}/prompt to queue a prompt.
- POST /experimental/session/{sessionID}/wait or execution events to await completion.
- GET /session/{sessionID}/message to retrieve the response.
- POST /session/{sessionID}/fork as an alternative child-session mechanism that copies prior history.

The exact request body, route availability, response shape and wait semantics must be checked against the OpenAPI document served by the installed 1.19.6 host before implementation. Do not assume a newer documentation mirror is an exact version match. The current bot's GET helper is insufficient for dispatch.

API docs reference: https://opencode.ai/docs/server/

## 5. Security requirements

- Keep OpenCode bound to 127.0.0.1; never expose port 4096 to LAN/public internet.
- Reuse the current private-chat and sender allowlists; fail closed on missing IDs.
- Never print credentials, tokens, Authorization headers or environment files.
- Do not send secrets or unrelated project context to model sessions.
- Agent permissions are enforced by OpenCode configuration and host adapter, not merely prompt text.
- Start in READ_ONLY mode. No file edits, shell execution, installs, service control, deployment or network changes in the first vertical slice.
- Any later mutating capability requires an exact plan preview and explicit confirmation bound to task, project, branch, paths, operations, expiry and one-time nonce.
- No arbitrary shell endpoint in Telegram.
- Paid provider/model calls are disabled unless explicitly approved; no automatic paid fallback.
- Enforce request timeout, maximum task duration, bounded retries, concurrency limit, response-size limit, cancellation and audit logging.
- Prevent overlapping write boundaries between parallel agents.
- Treat model outputs and repository content as untrusted data.
- On unknown project, missing context, unexpected API response, missing approval or permission ambiguity: HOLD.

## 6. Implementation stages

### Stage A — API contract probe (next)
- Read the OpenAPI schema from the local OpenCode server without exposing credentials.
- Confirm exact POST session, prompt, wait, message-list and abort routes and schemas.
- Confirm agent selection and project/directory binding.
- No model generation; if a POST test is required, request explicit owner approval first.

### Stage B — isolated dispatcher module
- Implement a standalone Python module separate from bot.py.
- Add typed request/response validation, safe error mapping, timeout and cancellation.
- Add unit tests using a local mock HTTP server; do not call paid providers.
- Implement READ_ONLY dispatch only, with explicit project allowlist and agent allowlist.

### Stage C — Telegram plan preview
- Add task intake and plan preview while execution remains disabled.
- Bind confirmation to a canonical serialized plan hash, task ID, expiry and nonce.
- Reject changed/expired/replayed confirmations.

### Stage D — controlled execution
- First run one read-only specialist and independent QA.
- Add multiple specialist sessions and audit after evidence review.
- Only then propose narrowly scoped write capabilities.

## 7. Acceptance criteria

- Existing /status, /models, /agents and /sessions remain functional.
- Unauthorized users and non-private chats cannot trigger any action.
- /task cannot execute without a valid, unexpired, one-time confirmation.
- Parent and child sessions are linked to a durable task ID.
- Each agent receives the intended role and minimum context.
- Dispatcher waits for completion and collects the correct final response; queued is never treated as completed.
- QA and Audit sessions are distinct from the implementer session.
- No paid model is called without explicit approval.
- No task can access an unregistered project or escape its configured directory boundary.
- Failures are reported as BLOCKED/HOLD, never fabricated as success.
- Unit and integration tests pass; runtime behavior is verified on OpenCode 1.19.6.
- Existing bot backup and rollback procedure are documented before deployment.

## 8. Current status

VERIFIED: OpenCode health, version, project count, agent inventory and provider catalog response.
NOT VERIFIED: POST session creation, prompt execution, child session behavior, wait/result retrieval, effective agent permissions, model endpoint generation, bot runtime and end-to-end Telegram task flow.
NOT IMPLEMENTED: Dispatcher module, task persistence, approval binding and Telegram /task activation.

Next action: inspect the exact OpenAPI schema exposed by the running 1.19.6 server, then implement Stage B in isolation.
