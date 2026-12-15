# Audit Orchestrator — Policy Guard (Phase 1)

This package currently contains only a pure policy function and unit tests. It is not wired to GitHub, OpenCode, Telegram, Dispatcher or Model Router.

## Contract
- Default model allowlist is empty.
- A task must be explicitly approved.
- Model ID must exactly match the explicit allowlist.
- Pricing must be marked `verified_free` and carry non-empty evidence.
- Paid inference and automatic paid fallback are rejected.
- Every child task must be checked independently; parent approval is not inherited.

The caller is responsible for loading the allowlist from a trusted, current, owner-reviewed source and for calling the guard immediately before every parent/child dispatch. Never infer that a model is free from its name or a provider catalog listing.

## Test
From this directory:

```bash
python -m unittest discover -s tests/audit-orchestrator -v
```

The test suite uses only the Python standard library. No provider, network, credentials or inference calls are made.
