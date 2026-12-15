# Beget AI Gateway model catalog integration

## Status

Design-only specification. No runtime router, OpenCode configuration, Telegram service, API key, or paid inference call is changed by this document.

## Confirmed provider contract

- Base URL: `https://api-llm.beget.com/v1`.
- Model discovery: `GET /v1/models`.
- The gateway is OpenAI-compatible.
- The provider states that the catalog can change: models may be added or removed and prices may change.
- The provider recommends obtaining the current model catalog from the panel or `GET /v1/models`, rather than hardcoding a permanent list in application code.
- The gateway documents chat completions and `/v1/embeddings`; discovery must not invoke either generation endpoint.

Source: official Beget AI Gateway documentation, https://beget.com/ru/kb/manual/ai-gateway

## Repository findings

At the time this design was written, the `main` branch tree contains `registry/MODELS_AND_PROVIDERS.md` but no runtime model router or `config/model-routing.json`. The pricing work is isolated on branch `docs/model-routing-budget-roadmap`.

Therefore this change records an integration contract only. Runtime implementation must wait until the actual router module and its tests are identified on the intended development branch.

## Required architecture

1. **Discovery client**
   - Perform only `GET /v1/models`.
   - Use the base URL above.
   - Obtain the API key from the existing secret mechanism at runtime; never write it to files, logs, commits, or error messages.
   - Apply bounded connection/read timeouts and a bounded response size.
   - Do not retry authentication, permission, malformed-response, or other non-transient errors indiscriminately.
   - Never call chat completions or embeddings during catalog discovery.

2. **Normalize without guessing**
   - Preserve each exact provider model ID returned by the endpoint.
   - Keep the provider's raw model identifier separate from the human-readable display name.
   - Do not derive an ID from a display name.
   - Record retrieval timestamp and source.
   - Treat missing pricing, context limits, capabilities, or ownership as unknown (`null`).
   - Do not assume that an ID returned by discovery is callable by every agent or supports tools.

3. **Reconcile with the curated registry**
   - `config/model-pricing.json` is a human-reviewed snapshot, not the live source of truth.
   - Join entries only by exact verified model ID, or by an explicitly reviewed mapping.
   - Report unmatched, renamed, removed, and newly discovered models.
   - Do not overwrite reviewed prices silently.
   - If the endpoint does not return prices, retain the last reviewed price and mark its verification timestamp; do not infer a price from another provider or model family.

4. **Routing gates**
   - Allow only explicitly approved model IDs.
   - Keep free-model routing and paid-model routing separate.
   - A paid model is ineligible if its exact ID, current price, or required capabilities are unknown.
   - Before every paid request, estimate the maximum cost using bounded input/output tokens and enforce the remaining monthly budget.
   - Reject the request before network inference if it would exceed the remaining budget.
   - Record model ID, price snapshot/version, token usage, estimated cost, actual reported cost when available, and budget remaining.
   - Do not silently fall back from a free model to a paid model.

5. **Authorization boundary**
   - Experimental budget: 500 RUB, included in the 2,000 RUB monthly cap.
   - Monthly cap: 2,000 RUB.
   - Real paid calls: not authorized.
   - Balance top-ups: not authorized.
   - Automatic paid fallback: disabled.
   - These controls remain hard-disabled until the user separately authorizes the first paid call.

## Required tests before implementation is accepted

- Discovery calls only `GET /v1/models`.
- No completion/embedding endpoint is called during sync.
- API key is not included in logs or raised errors.
- Missing or malformed model IDs are rejected, not synthesized.
- Missing prices remain unknown and block paid routing.
- A changed or removed model is reported without silently changing active routing.
- Budget boundary, maximum-token estimate, and exhausted-budget cases block before inference.
- Paid fallback remains disabled.
- Provider errors do not trigger unsafe retries.
- Catalog refresh failure preserves the last-known snapshot and marks it stale.

## Next implementation step

Locate the actual router and its tests on the active development branch. Implement the read-only discovery client and reconciliation layer there, with no paid inference calls and no change to the live Telegram bot. Do not modify global OpenCode configuration or deploy as part of this work.
