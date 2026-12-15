# UNIVERSAL-AI-TEAM — Dispatcher Safety Repair

**Status:** Approved task specification; implementation not yet verified.  
**Scope:** Local working tree only, on the existing task branch.  
**Repository:** `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`

## Objective

Repair the OpenCode dispatcher so every model invocation is fail-closed and free-only, and so bounded failover is actually used by the dispatch path. Preserve existing user work and the public dispatcher API.

## Strict change boundary

Modify exactly these two files:

1. `integrations/opencode/dispatcher.py`
2. `tests/opencode/test_dispatcher.py`

Do not modify any other file. If implementation genuinely requires a third file, stop and report why; do not expand scope.

Do not:
- switch branches, reset, clean, stash, or overwrite user changes;
- change Telegram code, `config/model-routing.json`, global OpenCode configuration, services, or production files;
- read secrets, tokens, API keys, private keys, or `.env` files;
- install packages or change system settings;
- commit, push, merge, deploy, or run live model inference;
- use paid models, paid fallback, or `--auto`.

Work only in `/root/UNIVERSAL-AI-TEAM`. Preserve all pre-existing and untracked work. If permissions are denied, stop; do not retry the same permission or work around it.

## Mandatory invocation-time policy

Immediately before **every** `send_message` call, including Lead synthesis, verify all of the following against fresh runtime information:

1. Model ID is a complete `provider/model` identifier.
2. Provider is exactly `opencode`; reject Beget and every other provider.
3. Model passes `guaranteed_free_model(model_id, policy)`.
4. Model is currently present in the active runtime model list.
5. The requested agent is currently present in the runtime agent list.

If runtime information cannot be fetched, is malformed, or any check fails, fail closed: do not send the message and return a clear blocked result. Do not rely solely on a previously generated plan or cached runtime state. Never substitute a paid, unknown, or unverified model.

## Failover requirements

- Integrate failover into the actual `dispatch_plan` execution path; an unused helper is not an implementation.
- Restrict backup candidates to the same role's configured `role_candidates`. Do not select arbitrary active models from other roles.
- Every attempted model must independently pass all invocation-time policy checks above.
- Retry only for confirmed HTTP 429, or an explicit, unambiguous quota/rate-limit/exhausted-credits response.
- Do not retry HTTP 400, 401, 403, 500, generic 5xx, timeout, network/connection errors, unknown errors, or runtime discovery failures.
- Use a bounded attempt count and the existing shared deadline. Do not start an attempt after the deadline.
- Use a distinct session for each model attempt. Avoid creating an unnecessary initial session before the failover helper creates its own session.
- Clean up/abort each failed attempt at most once, safely. Do not abort a successful session.
- Never rerun a role that has already completed successfully.
- Preserve the exact task prompt and required prior-role context across attempts; do not silently drop or duplicate context.
- Keep Lead synthesis on its intended parent session, but perform a fresh invocation-time model and agent check immediately before its send. Do not accidentally route Lead synthesis through a child-session path.

## Result and observability requirements

For each role execution, preserve and expose at least:
- original/planned model;
- actual model used;
- attempt count;
- successful session ID;
- final status;
- safe, non-secret error summary when blocked or failed;
- ordered attempt history (model, session ID where created, outcome/reason).

Never include credentials, authorization headers, tokens, or secret-bearing response bodies in errors or logs. Preserve existing public API and result compatibility where practical; document any unavoidable internal shape adjustment in code comments and tests.

## Required tests

Extend the existing mock/unit tests in `tests/opencode/test_dispatcher.py`. At minimum cover:

### Invocation-time checks
- planned model becomes inactive before send;
- planned agent disappears before send;
- paid/non-OpenCode model is substituted;
- malformed or unknown model ID;
- runtime discovery unavailable or malformed;
- Lead synthesis performs its own fresh recheck;
- no message is sent when any required check fails.

### Failover and retry policy
- HTTP 429 triggers a permitted same-role free backup;
- explicit quota/rate-limit/exhausted-credit response triggers a permitted backup;
- HTTP 400, 401, 403, 500, generic 5xx, timeout, network error, and ambiguous error do not retry;
- no eligible same-role free backup blocks cleanly;
- shared deadline and attempt bound are respected;
- each attempt uses a unique session ID;
- each failed session is cleaned up at most once;
- successful session is not aborted;
- completed roles are not repeated;
- prompt and prior completed-role context are preserved across attempts.

### Routing coverage
- exercise all six routing levels with mocks;
- verify required roles either execute under the policy or are explicitly skipped/held safely;
- verify no paid or unverified model can reach `send_message`.

Tests must be deterministic and offline. Do not make live OpenCode, provider, Telegram, GitHub, or model-inference calls from tests.

## Verification commands

Run only after the scoped edits are complete:

```bash
cd /root/UNIVERSAL-AI-TEAM || exit 1
git status --short
git diff --check
git diff -- integrations/opencode/dispatcher.py tests/opencode/test_dispatcher.py
python -m unittest discover -s tests/opencode -p 'test_*.py' -v
```

Do not run broad integration suites or live services as part of this task.

## Completion report — required

Report:
1. exact changed-file list (must contain only the two permitted paths);
2. concise explanation of the implementation and fail-closed behavior;
3. complete diff for both files;
4. exact test command and full pass/fail summary;
5. coverage of each required scenario, marking any untested item explicitly;
6. `git diff --check` result;
7. remaining limitations and anything not verified.

Do not claim failover is implemented unless the main dispatch path demonstrably invokes it. Do not claim live execution is verified: this task is mock/unit-test-only.

## Acceptance rule

The work is **not accepted** merely because tests pass. It must also be shown from the diff and tests that every `send_message` path (including Lead synthesis) is guarded by fresh runtime checks, failover is wired into `dispatch_plan`, backup candidates are role-scoped, and retry/session-cleanup rules are enforced.

Until those conditions are evidenced, report status as:

**MOCK TESTED, LIVE EXECUTION BLOCKED** (or **NOT VERIFIED** if the mock tests have not passed).
