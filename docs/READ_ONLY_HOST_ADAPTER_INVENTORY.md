# Read-only technical inventory — Host Adapter and executor routes

**Repository:** `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`  
**Audited snapshot:** `recovery/dispatcher-local-source`  
**Audited commit:** `3f245566be647bc131299d4f60e144259f50816e`  
**Audit mode:** read-only source inspection; no runtime calls, installs, code changes or service actions  
**Related architecture:** ADR-0012 and `docs/ARCHITECTURE_BLUEPRINT_HOST_ADAPTER.md`  
**Status:** preliminary source-level inventory; runtime enforcement remains unverified

## 1. Executive result

The current repository snapshot does **not** have one universal execution route. At least three independent production-code paths can create OpenCode sessions and submit agent messages:

1. Host Adapter: `integrations/host-adapter/adapter.py`.
2. OpenCode Dispatcher: `integrations/opencode/dispatcher.py`.
3. Telegram bot: `integrations/telegram-bot/bot.py`.

The Telegram task path directly calls OpenCode's API rather than submitting the task through the Host Adapter. The Dispatcher also owns a direct OpenCode client and creates/sends sessions itself. Therefore, the Adapter is not currently a mandatory control-plane boundary.

The Host Adapter has useful fail-closed registry and path-policy helpers, but the source does not demonstrate that those helpers are enforced for every actual OpenCode file read. The permission map is computed in QA code but is not passed to the actual message request. Existing tests prove helper behavior and session-directory scoping, not runtime denial of unauthorized file reads.

**No code or runtime was changed during this inventory.**

## 2. Exact source snapshot and scope

The recursive Git tree for the audited commit returned 30 tracked files matching the inspected source/config/test extensions (`.py`, `.sh`, `.service`, `.yml`, `.yaml`, `.json`). The tree was not truncated.

Relevant production files inspected:

- `integrations/host-adapter/adapter.py`
- `integrations/host-adapter/project_security.py`
- `integrations/host-adapter/project_registry.py`
- `integrations/host-adapter/universal-ai-team-adapter.service.example`
- `integrations/opencode/dispatcher.py`
- `integrations/opencode/model_selection.py`
- `integrations/telegram-bot/bot.py`
- `integrations/telegram-bot/router.py`
- `integrations/telegram-bot/task_store.py`
- `registry/projects/rusturisto.json`
- `scripts/kali-opencode-session-smoke.py`
- `scripts/kali-staging.sh`

Relevant tests/workflow inspected:

- `tests/host-adapter/test_adapter_api.py`
- `tests/host-adapter/test_project_registry.py`
- `tests/opencode/test_dispatcher.py`
- `tests/opencode/test_model_selection.py`
- `tests/telegram-bot/test_router.py`
- `tests/telegram-bot/test_task_store.py`
- `.github/workflows/host-adapter-verification.yml`

This is a source-level audit of the pinned snapshot, not proof of the currently deployed Kali filesystem or running service configuration. Secrets and `.env` contents were not read.

## 3. Executor invocation inventory

### E1. Host Adapter → OpenCode API

**File:** `integrations/host-adapter/adapter.py`

- `oc(method, path, payload)` — common HTTP client to the local OpenCode API (around line 68).
- `create_session()` — POST `/session` (around line 109–119).
- `send_agent_message()` — POST `/session/{id}/message` (around line 145–164).
- `stage_explore()` — calls `send_agent_message()` (around line 167–183).
- `stage_qa()` — creates an independent QA session and calls `send_agent_message()` (around line 186–225).
- `abort()` — POST `/session/{id}/abort` (around line 257–270).
- `do_GET /health` — reads OpenCode health (around line 312–320).

Ingress routes are handled in `Handler.do_POST()` (around line 329 onward): `/sessions`, `/stage-explore`, `/stage-qa`, `/report`, `/evidence`, `/abort`. POST requests are loopback-only and HMAC-checked. This is a staging API, not a general-purpose execution gateway.

**Important finding:** `stage_qa()` computes `opencode_permission_rules(project)` but the returned `rules` value is not passed to `send_agent_message()` or the OpenCode session/message request. `send_agent_message()` sends a fixed tools map (read/glob/grep/list true; bash/edit/task/webfetch/websearch false), but no per-project read permission map is shown as enforced in the request.

### E2. OpenCode Dispatcher → OpenCode API

**File:** `integrations/opencode/dispatcher.py`

- `OpenCodeClient._request()` — authenticated HTTP transport to loopback OpenCode API (around line 221 onward).
- `OpenCodeClient.create_session()` and `send_message()` are the client operations used by the dispatcher.
- `OpenCodeDispatcher.dispatch_plan()` — creates a Lead session and specialist sessions, then calls `_run_session()` for each specialist and Lead synthesis (around lines 1618–1745).
- `_run_session()` sends the agent message and waits for completion (around lines 1279–1296).
- `_run_session_with_failover()` contains another session-create/message route (around lines 1298 onward), but the audited `dispatch_plan()` path calls `_run_session()`, not the failover method.

The dispatcher sends a `READ_ONLY_TOOLS` map to OpenCode. This is an application/API permission request and must not be treated as proof of OS-level isolation or file-read authorization.

### E3. Telegram bot → OpenCode API (bypass)

**File:** `integrations/telegram-bot/bot.py`

- `oc()` — direct authenticated OpenCode GET client (around line 128).
- `oc_post()` — direct authenticated OpenCode POST client (around line 145).
- `_submit_task()` — task ingress creates an OpenCode session with `oc_post("/session?...")`, then sends `oc_post("/session/{id}/message")`, and may read the transcript with `oc()` (around lines 328–405).
- Telegram message handlers and the New Task panel route into `_submit_task()` (around lines 533–558 and 802–805).

The bot also has `adapter_request()` and `adapter_health()` helpers (around lines 157–177), but the inspected `_submit_task()` implementation does not call `adapter_request()`. The existence of an Adapter client helper does not make the Adapter mandatory.

The task prompt says PLAN ONLY. That is an instruction to the agent, not a runtime security boundary. The Telegram README itself describes this task route as a single planning-agent request and says the Host Adapter remains unchanged.

### E4. Smoke-test script → OpenCode API

**File:** `scripts/kali-opencode-session-smoke.py`

The script directly POSTs `/session` to OpenCode for two temporary project roots and checks that session listings are scoped to each directory. Its own output explicitly says:

- session-directory isolation: tested;
- real file-read isolation: NOT TESTED.

This is a diagnostic script, not a production ingress route.

### E5. Non-executor tooling

**File:** `scripts/kali-staging.sh`

The script checks the OpenCode binary version, compiles Host Adapter Python files and optionally runs tests/smoke tests. The inspected script does not submit an agent task itself.

The audited recursive tree contained no additional production Python/shell integration file identified as a separate executor client beyond E1–E3. Test fixtures and mock OpenCode servers are test-only and are not production routes.

## 4. H1–H6 security gap matrix

Legend: **Partial** = some useful control exists, but required end-to-end enforcement is incomplete. **Absent** = source shows the required control is not implemented. **Unverified** = source/tests do not establish runtime behavior.

| ID | Requirement | Source evidence | Assessment |
|---|---|---|---|
| H1 | One ingress and one executor route | Telegram `_submit_task()` directly calls `oc_post()`; Dispatcher calls OpenCodeClient directly; Adapter has separate route | **Absent — critical** |
| H2 | Project/path authorization enforced at runtime | Registry and `authorize_path()` helpers exist; helper tests cover traversal/symlink; actual message path does not call `authorize_path()`; computed OpenCode rules are unused; runtime smoke explicitly does not test file reads | **Partial in helpers; runtime enforcement unverified** |
| H3 | HMAC binds method + path + timestamp + nonce + body | Both bot and Adapter sign timestamp, nonce and body; method/path omitted; Adapter nonce cache is process-memory only | **Partial — request binding incomplete** |
| H4 | Dedicated non-root service identity | Example systemd unit specifies `User=root`, `Group=root`; secret paths are under `/root` | **Absent in supplied unit example** |
| H5 | Runtime tool/process/network sandbox | Tool flags disable bash/edit/task/web tools in some message paths; prompt text forbids network/commands; no demonstrated OS/container sandbox or network/process boundary in inspected code | **Partial at API/prompt layer; host enforcement unverified** |
| H6 | Fail-closed, recoverable execution | Registry denies unverified projects/empty path allowlist; HMAC and nonce checks exist; Adapter abort suppresses errors; Dispatcher failover is not wired into main dispatch path; runtime state/recovery across restart not proven | **Partial; recovery and consistent enforcement unverified** |

### H1 details

The Adapter cannot currently be considered the only executor gateway. The two independent direct callers are:

- Telegram task intake in `integrations/telegram-bot/bot.py`.
- Dispatcher execution in `integrations/opencode/dispatcher.py`.

The remediation must not merely replace the Telegram caller while leaving Dispatcher able to bypass the same authorization boundary. Define a single executor port and ensure only the Host Adapter/Execution Gateway implementation owns the OpenCode client credentials and executor transport.

### H2 details

Positive controls:

- Project IDs are syntax-validated and must resolve to a registered project.
- Registry requires `active_verified`, verified worktree, expected Git origin, allowed branch and non-empty path/operation allowlists.
- `authorize_path()` rejects absolute/traversal paths and resolved paths outside the root.
- Unit tests cover parent traversal, symlink escape, invalid operation and empty allowlist.

Gaps:

- The actual OpenCode message route does not invoke `authorize_path()` for each read.
- `opencode_permission_rules()` is computed in `stage_qa()` but unused.
- The fixed tools map allows the read tool without evidence that its file arguments are constrained by the registry allowlist.
- No test demonstrates that OpenCode cannot read a disallowed file at runtime.
- No OS/container isolation test covers mounts, symlinks/TOCTOU, unrelated host paths or cross-project reads.

Current registry state:

- `registry/projects/rusturisto.json` uses canonical ID `rusturisto`.
- Its worktree is `reported_unverified`, status is `registered_unverified`, verification is `unverified`, and `allowed_paths` is empty.
- Therefore the current checked-in registry does not authorize Host Adapter access to this project. A historical directory name such as `RUSTURISTO-C1` is not a valid project ID and must not be silently substituted.

### H3 details

Current signed payload on both sides is:

`timestamp + "." + nonce + "." + body`

The method and normalized request path are not included. The Adapter does enforce a timestamp window, nonce syntax, in-process replay check and constant-time HMAC comparison. However, the nonce cache is an in-memory dictionary; it is not shared across worker processes and does not survive restart. There are no inspected tests for method/path tampering, body tampering, nonce replay, timestamp expiry or concurrent replay.

### H4 details

The supplied service template explicitly runs as root. It also references credential files below `/root`. A non-root conversion therefore needs a coordinated service-account, file ownership, group/socket, state-directory and secret-file permission plan; changing only `User=` would likely break access or encourage unsafe broad permissions.

### H5 details

The Adapter message payload disables several OpenCode tools, but the read tool remains enabled. The Dispatcher also passes a read-only tool map. Prompts such as PLAN ONLY and instructions not to use network do not enforce those restrictions. The inspected files do not establish an OS sandbox, restricted mount namespace, seccomp/AppArmor profile, process-tree supervisor or outbound network policy for agent execution.

### H6 details

The registry is deliberately fail-closed for unverified projects and empty allowlists. Other weaknesses remain:

- Adapter `abort()` catches and discards all OpenCode abort errors, then marks the record `abort_requested`; the recorded state may overstate the actual result.
- Dispatcher `dispatch_plan()` invokes `_run_session()`, not `_run_session_with_failover()`.
- The failover helper builds candidates from all active guaranteed-free models rather than a role-specific eligible candidate set.
- The existing source review identified retry classification that can confuse generic 5xx responses with quota/rate-limit failures based on message text; typed error classification is required.
- The in-memory Adapter nonce cache and current session JSON records do not prove durable task lifecycle, idempotent side effects or recovery after process/host restart.

## 5. Existing tests and what they actually prove

| Test/source | What it proves | What it does not prove |
|---|---|---|
| `tests/host-adapter/test_project_registry.py` | Registry validation; allowed-branch/origin checks; helper-level traversal, symlink and operation denials; permission-map shape | That OpenCode enforces the map or cannot read a forbidden file |
| `tests/host-adapter/test_adapter_api.py` | Session-create request uses supported title metadata | HMAC correctness, route authorization, path enforcement, runtime isolation |
| `tests/opencode/test_dispatcher.py` | Dispatcher behavior against a mock OpenCode server; plan and tool-map behavior | Host Adapter gateway enforcement or real OpenCode file-read isolation |
| `tests/opencode/test_model_selection.py` | Model selection helper behavior and paid/unknown pricing denial in tested scenarios | Unified runtime routing across Telegram, Dispatcher and Adapter |
| `scripts/kali-opencode-session-smoke.py` | OpenCode session-list directory scoping for two roots | Real file-read isolation; script explicitly labels it NOT TESTED |
| `.github/workflows/host-adapter-verification.yml` | Runs unit tests and disposable OpenCode 1.19.6 session-directory isolation | Agent-level file-read denial, HMAC adversarial tests, non-root service execution, production Kali runtime |

No inspected Host Adapter test covers the HMAC request verifier. No test in the inspected suite demonstrates that a malicious/compromised agent cannot read outside its authorized path set at runtime.

## 6. File-level change plan (not authorized for implementation yet)

This is a proposed sequence. It is not a commit plan and does not authorize edits.

### Phase A — Close direct execution routes

1. `integrations/telegram-bot/bot.py`
   - Remove direct session creation/message submission from `_submit_task()`.
   - Submit a normalized Task request to the Control Plane/Adapter only.
   - Keep Telegram as ingress/UI; it must not load OpenCode credentials.
   - Add tests proving no direct OpenCode POST occurs during task intake.

2. `integrations/opencode/dispatcher.py`
   - Split orchestration from transport: dispatcher uses an injected executor port, not OpenCodeClient credentials/HTTP directly.
   - Make the gateway the only component allowed to create sessions/send messages/abort sessions.
   - Wire failover through the same gateway and policy context.
   - Add architecture tests that reject direct client imports/instantiation outside the gateway.

3. `integrations/host-adapter/adapter.py`
   - Evolve the staging adapter into the authenticated Execution Gateway only after the contract and sandbox design are approved.
   - Centralize authorization before session creation, every message, tool action, retry and abort.
   - Do not broaden endpoints until policy and idempotency are defined.

4. `tests/host-adapter/test_adapter_api.py`, new `tests/architecture/test_single_executor_gateway.py`, and Telegram tests
   - Assert all ingress requests reach the gateway.
   - Assert no direct OpenCode POST from Telegram.
   - Assert all dispatcher operations are mediated by the gateway.

### Phase B — Enforce project and path isolation

1. `integrations/host-adapter/project_security.py`
   - Retain helper validation but define a robust canonical path policy.
   - Add explicit handling for symlinks, race conditions and directory/file resolution.
2. `integrations/host-adapter/adapter.py`
   - Derive per-task permission context from the canonical registry.
   - Ensure the actual runtime consumes the policy; do not leave `rules` unused.
3. `integrations/host-adapter/project_registry.py` and `registry/projects/*.json`
   - Preserve default deny; require a separately reviewed project verification process before populating allowlists.
   - Resolve canonical project IDs only; no implicit aliases.
4. Sandbox/runtime configuration (new dedicated module/config and systemd/container policy)
   - Enforce workspace-only mounts and least privilege outside the model prompt.
   - Deny network by default and constrain process/tool capabilities.
5. Tests:
   - New OpenCode runtime canary with a permitted marker file and forbidden marker files outside the allowlist.
   - Traversal, absolute path, symlink, hardlink (where relevant), cross-project and TOCTOU adversarial tests.
   - Verify denial at the actual executor/runtime boundary, not only helper return values.

### Phase C — Harden HMAC and request lifecycle

1. `integrations/host-adapter/adapter.py`
   - Sign HTTP method, canonical path, timestamp, nonce and body digest.
   - Validate canonicalization consistently.
   - Replace process-local replay state with an atomic shared/durable nonce store or a single-process guarantee backed by deployment controls.
2. `integrations/telegram-bot/bot.py`
   - Generate the exact same canonical signature payload; include method and path.
3. New `tests/host-adapter/test_request_auth.py`
   - Reject method tampering, path tampering, body tampering, expired/future timestamps, invalid nonce and nonce replay.
   - Race two simultaneous uses of one nonce; exactly one may be accepted.
   - Verify restart/replay behavior according to the chosen nonce-store design.

### Phase D — Least-privilege service account

1. `integrations/host-adapter/universal-ai-team-adapter.service.example`
   - Replace root execution with a dedicated non-login account.
   - Define explicit `StateDirectory`, `RuntimeDirectory`, protected credentials and systemd hardening.
2. Secret/state deployment documentation
   - Specify ownership and modes for Adapter and OpenCode credentials without exposing secret values.
3. Tests/operational verification
   - Run service as the dedicated user.
   - Prove it cannot read unrelated home directories, system secrets or other project workspaces.
   - Verify only required directories are writable.

### Phase E — Fail-closed lifecycle and Dispatcher

1. `integrations/host-adapter/adapter.py`
   - Preserve abort failures in structured result/evidence; never report an abort as successful if OpenCode rejected it.
   - Add idempotency keys for state-changing operations.
2. `integrations/opencode/dispatcher.py`
   - Use one typed retry classifier.
   - Limit attempts, elapsed time and budget.
   - Restrict failover candidates to the same role's eligible verified-free set.
   - Wire failover into the actual dispatch path or remove the misleading unused path.
   - Persist attempt/result state before transitions.
3. `integrations/telegram-bot/task_store.py`
   - Use a durable worker/queue boundary; distinguish planning, execution, review and terminal completion.
4. Tests:
   - Retryable vs non-retryable typed errors, generic 5xx, max attempts, duplicate request, cancellation, abort failure, worker restart and recovery.
   - Confirm no paid fallback without explicit approval.

## 7. Proposed acceptance test matrix

| ID | Test | Required result |
|---|---|---|
| AT-01 | Telegram task intake with mocked gateway | Gateway called once; no direct OpenCode session/message POST |
| AT-02 | Dispatcher with fake executor port | All create/send/abort operations pass through gateway |
| AT-03 | Static architecture scan | Direct OpenCode transport forbidden outside gateway modules |
| AT-04 | Authorized file read | Only allowlisted file can be read by actual agent runtime |
| AT-05 | Forbidden file read | Secret/out-of-scope file read denied by runtime |
| AT-06 | Cross-project access | Agent cannot read another project's marker |
| AT-07 | Symlink/traversal/TOCTOU | Runtime denies escape attempts |
| AT-08 | HMAC method/path/body tampering | Every modified request rejected |
| AT-09 | Nonce replay and concurrency | Exactly one request accepted per nonce |
| AT-10 | Expired approval/unknown project/empty allowlist | Execution denied before OpenCode session creation |
| AT-11 | Non-root service | Dedicated identity; unrelated host paths inaccessible |
| AT-12 | Tool/network/process attempt | Runtime blocks unauthorized action and records evidence |
| AT-13 | Abort failure | Task not marked successfully aborted; error retained |
| AT-14 | Dispatcher failover | Bounded role-specific retry; generic 5xx not retried as quota |
| AT-15 | Restart recovery | Durable state restored without duplicate side effects |
| AT-16 | Paid fallback | No paid model selected without explicit task-bound approval |

## 8. Recommended order and blockers

**Priority 0 — stop treating Adapter as universal until H1 is fixed.** Keep current execution in a non-production/test-only posture while the routes remain split.

**Priority 1 — define the gateway contract and remove Telegram/Dispatcher bypasses.** This is the prerequisite for meaningful authorization enforcement.

**Priority 2 — prove real runtime file isolation.** Helper unit tests and session-directory listing are insufficient.

**Priority 3 — bind HMAC to method/path and make replay protection deployment-safe.**

**Priority 4 — move the Adapter to least privilege and complete lifecycle/failover correctness.**

Do not activate the current Rusturisto registry entry as a shortcut: its checked-in state is unverified and its path allowlist is empty.

## 9. Audit limitations and next gate

This inventory is grounded in the pinned GitHub source snapshot. It does not establish:

- the exact files currently deployed under `/opt/universal-ai-team` or `/root/UNIVERSAL-AI-TEAM` on Kali;
- whether the running Telegram service uses this exact commit;
- the live OpenCode configuration or effective permission behavior;
- actual OS/container isolation, service account, filesystem ACLs or network policy;
- current local uncommitted changes on Kali.

Before implementation, compare the deployed Kali commit and service configuration to the audited snapshot using read-only commands. Do not read secrets or `.env` contents. If the deployed snapshot differs, repeat the route inventory against the exact deployed commit.

**Implementation gate:** no Host Adapter code changes are authorized by this document. The next approval package must contain the deployed-commit match, final gateway contract, sandbox design, exact file list, rollback plan and test plan.