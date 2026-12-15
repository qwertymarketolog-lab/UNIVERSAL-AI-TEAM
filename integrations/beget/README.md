# Beget model catalog discovery

Read-only discovery utility for the Beget AI Gateway. It is deliberately separate from the OpenCode session dispatcher and Telegram bot.

## What it does

- Calls only `GET https://api-llm.beget.com/v1/models`.
- Reads the API key from `BEGET_API_KEY` in the process environment.
- Preserves exact provider IDs returned by Beget.
- Compares those IDs with the `beget/*` candidates in the existing `config/model-routing.json` policy.
- Prints a JSON snapshot and reconciliation report to stdout.

## What it does not do

- Does not call Chat Completions or embeddings.
- Does not infer model IDs from display names.
- Does not infer prices, context limits, tool support, or role suitability.
- Does not edit `config/model-routing.json` or OpenCode configuration.
- Does not enable any model, invoke paid inference, or activate paid fallback.
- Does not write a snapshot file; redirect stdout only when an operator deliberately wants to retain a snapshot.

## Run

From the repository root, with the key already present in the environment:

```bash
python integrations/beget/model_catalog.py
```

Optional arguments:

```bash
python integrations/beget/model_catalog.py --routing-config config/model-routing.json --timeout 10
```

Do not put the key in a command-line argument, shell history, source file, or log. The utility reports HTTP status and safe error categories only; it does not print response bodies or authentication material.

## Interpretation

- `matched_candidates`: configured `beget/<id>` candidates whose exact `<id>` is in the live catalog. This is discovery only, not approval to execute.
- `unmatched_candidates`: configured candidates absent from the current catalog.
- `discovered_unassigned_model_ids`: provider IDs not currently referenced by the routing policy.
- Embedding IDs remain unassigned unless the routing policy explicitly references them; the utility does not classify models by name.

Catalog presence does not prove that a model can complete inference, supports tools, or is appropriate for a role. Those checks require a separately approved test. The repository's paid-call authorization remains false and automatic paid fallback remains disabled.

## Tests

```bash
python -m unittest discover -s tests/beget -p 'test_*.py' -v
```

All tests use mocked HTTP responses; no API key or live provider call is required.
