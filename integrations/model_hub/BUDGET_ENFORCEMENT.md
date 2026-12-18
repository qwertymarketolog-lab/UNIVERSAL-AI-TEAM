# Per-task budget enforcement

The Model Hub budget ledger is a persistent SQLite accounting component wired
into the gateway's paid-request path. The server creates it at
\`UAT_MODEL_HUB_BUDGET_DB\` or defaults to
\`~/.local/state/uat-model-hub/budget.sqlite3\`. Paid inference remains disabled
unless \`UAT_MODEL_HUB_ALLOW_PAID=true\` is explicitly set. A verified free-model
execution adapter is still required before automatic fallback can be used.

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

This commit does not turn on paid inference and does not alter the provider
allow-list. Native OpenCode free models are currently catalogued as
UNKNOWN/unverified, and the production server does not yet inject a verified
free fallback executor. Therefore the budget guard is active for any explicitly
enabled paid gateway request, but automatic paid-to-free switching is not yet
active in the production server.
