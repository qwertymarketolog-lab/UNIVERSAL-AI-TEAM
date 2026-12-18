# Per-task budget enforcement

The Model Hub budget ledger is a persistent SQLite accounting component wired
into the gateway's paid-request path. The server creates it at
\`UAT_MODEL_HUB_BUDGET_DB\` or defaults to
\`~/.local/state/uat-model-hub/budget.sqlite3\`. Paid inference remains disabled
unless \`UAT_MODEL_HUB_ALLOW_PAID=true\` is explicitly set. The optional OpenCode CLI free executor is available, but it is activated only after
installing the no-tools fallback agent and explicitly enabling its server flag.

## User limits

Only 30, 60, 90, and 120 RUB are accepted. A task's limit is immutable after
its first reservation. A new task receives a new budget row and starts at the
selected limit.

## Safety model

- Every paid request must have a task ID, a RUB price per 1M input/output
  tokens, and an explicit bounded `max_tokens`.
- Before inference, the ledger reserves a conservative amount based on UTF-8
  message bytes plus tokenization overhead and the requested output ceiling.
- SQLite `BEGIN IMMEDIATE` serializes concurrent reservations.
- Provider-reported usage settles the reservation. Missing usage must retain
  the reservation rather than refunding unverified spend.
- If a provider reports actual cost above the reservation, the overrun is
  recorded and all subsequent paid reservations for that task are blocked.
- A budget limit is per task, not a calendar-period allowance.
- Paid requests require \`metadata.task_id\`, unique \`metadata.request_id\`,
  \`metadata.budget_rub\` (30/60/90/120), and an explicit \`max_tokens\`.
- If a paid request reaches its budget or known exhausted quota, the gateway
  calls the injected free fallback only when the requested free model is in its
  configured allowlist. Without that executor, the request returns a fail-closed
  budget error; it never silently chooses another paid model.

## Deliberate activation gate

Paid inference remains disabled by default and the provider allow-list is unchanged.
Automatic fallback is opt-in: install the no-tools OpenCode agent and session
plugin, then set `UAT_MODEL_HUB_ENABLE_OPENCODE_FREE_FALLBACK=true`. The only
fallback model enabled by default is the previously smoke-tested
`opencode/deepseek-v4.1-flash-free`. Set `UAT_MODEL_HUB_ALLOW_PAID=true` only
after confirming live Beget prices and quotas. Unknown prices remain DENY.

## OpenCode setup

From the repository root, preview and install the two local components:

```bash
python3 scripts/apply-opencode-budget-fallback-agent.py
python3 scripts/install-opencode-budget-plugin.py

python3 scripts/apply-opencode-budget-fallback-agent.py --apply
python3 scripts/install-opencode-budget-plugin.py --apply
```

The plugin is installed into `~/.config/opencode/plugins/`, where OpenCode
loads global local plugins. It sends the current OpenCode session ID as the
task ID, a unique request ID per model call, and the selected RUB budget as
headers to the `uatmodelhub` provider. A model request may supply `metadata.budget_rub`; the plugin carries that
selection through the rest of the session. Otherwise it reads
`UAT_TASK_BUDGET_RUB` from the OpenCode process environment. The default is
30 RUB.

The server-side flags are deliberately separate:

- `UAT_MODEL_HUB_ALLOW_PAID=true` enables explicitly budgeted paid calls.
- `UAT_MODEL_HUB_ENABLE_OPENCODE_FREE_FALLBACK=true` enables the native
  OpenCode free executor.
- `UAT_MODEL_HUB_FREE_FALLBACK_MODELS` is an explicit comma-separated
  allowlist; default: `opencode/deepseek-v4.1-flash-free`.
- `UAT_MODEL_HUB_BUDGET_DB` selects the persistent SQLite ledger path.

A request without valid task metadata, a supported budget, verified RUB
per-million pricing, or bounded output tokens is denied before paid inference.
