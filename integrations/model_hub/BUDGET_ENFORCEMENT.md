# Per-task budget enforcement

The Model Hub budget ledger is a persistent SQLite accounting primitive. It is
not enabled for inference until the gateway is explicitly wired to it and a
verified free-model execution adapter is configured.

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

## Deliberate activation gate

This commit does not turn on paid inference, does not alter provider policy,
and does not claim that free fallback is live. Native OpenCode free models are
currently catalogued as UNKNOWN/unverified and Model Hub has no verified
execution adapter for them. The gateway must not silently pretend those models
can run. The next integration step must wire the ledger into the paid request
path and add a verified free fallback executor before automatic switching is
enabled.
