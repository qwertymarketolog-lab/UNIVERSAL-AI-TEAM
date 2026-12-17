# AI Provider Integration Plan — AnyModel + Beget

Status: proposed, documentation-only plan. No provider configuration or runtime has been changed.
Prepared: 2026-12-17

## Objective

Introduce AnyModel as an additional provider in the existing UAT/OpenCode architecture while preserving Beget, existing agent definitions, routing behavior and working configuration.

## Non-goals

- Do not replace Beget or change the default provider.
- Do not rewrite the global OpenCode configuration.
- Do not store API keys, tokens or account identifiers in Git.
- Do not make the private governance repository public.
- Do not claim AnyModel is operational before live tests pass.
- Do not add a new database or orchestration service solely for this integration.

## Current architectural fit

The central architecture already separates governance, context assembly, coordination, execution adapters, verification/evidence and interface layers. Provider integration belongs in the execution adapter and model/provider registry. The coordinator should select a logical model capability; provider-specific identifiers and transport details belong in provider profiles.

Keep the existing execution flow:

Owner request → task record → context assembly → plan/approval → coordinator dispatch → provider/runtime adapter → independent QA → evidence record.

No provider should gain broader tool or filesystem permissions merely because it is added to the model catalog.

## Target design

### 1. Provider profile

Represent each provider independently with these fields:

- provider key: `anymodel` or `beget`;
- API protocol: OpenAI-compatible where verified;
- base URL: supplied through local configuration, never committed if it contains credentials;
- authentication source: environment variable or local secret manager;
- model ID map: exact provider model IDs;
- capability flags: chat, streaming, tools, JSON/structured output, vision, embeddings;
- pricing: currency, input rate, output rate or explicitly defined blended rate, billing unit, effective date and source;
- operational limits: context window, max output, rate limits, timeout;
- verification: status, timestamp, test artifact reference.

Do not treat missing capability metadata as supported. Unknown values remain UNKNOWN.

### 2. Adapter boundary

Prefer the existing OpenAI-compatible provider mechanism if the installed OpenCode version supports the required configuration. Add a distinct provider namespace rather than aliasing AnyModel models under Beget.

If native configuration cannot express a required behavior, propose a narrow adapter with:
- explicit provider/model allowlist;
- request and response normalization;
- bounded timeout and retry policy;
- sanitized structured logs;
- no logging of authorization headers or secret values;
- explicit error mapping;
- per-provider usage and cost capture.

Do not implement a custom proxy until a configuration-only proof demonstrates it is necessary.

### 3. Model routing

Agents should request task capabilities (for example, `coding.fast`, `reasoning.general`, `architecture.deep`, `review.independent`) and the router should resolve them to verified provider/model pairs.

During the first integration phase, retain current explicit model IDs and use AnyModel only in a manual test profile. Automatic fallback is disabled until equivalence and idempotency are proven.

### 4. Cost estimator

For providers with separate rates:

`estimated_cost = input_tokens × input_rate + output_tokens × output_rate`

For a provider that publishes one rate per 1M tokens, do not assume its meaning. Once the provider confirms the billing rule, encode it explicitly (for example, a blended rate or a rate applied to both token classes) and retain the raw usage fields.

Every estimate must include:
- provider and exact model ID;
- input/output token assumptions;
- rate source and effective date;
- currency;
- whether reasoning/cached tokens are included;
- estimate range and uncertainty.

The dashboard must label estimates as estimates and reconcile them against actual provider usage after execution.

### 5. Fallback

Fallback must be opt-in per task and limited to transient availability failures. Do not silently switch providers on:
- authentication/permission errors;
- invalid model IDs;
- context-length errors;
- malformed tool calls;
- policy or safety refusals;
- budget exhaustion.

A fallback candidate must have passed the same task-specific capability tests. Preserve the original failure and record the provider/model actually used.

### 6. Secrets and configuration

- Keep API keys in environment variables or a local secret manager.
- Use distinct credentials for AnyModel and Beget.
- Never put secrets in `opencode.json` committed to Git, prompts, logs, screenshots or task artifacts.
- Back up the active config before any approved local change.
- Merge only the provider entry; preserve all existing providers, agents, permissions and defaults.
- Do not change the host configuration as part of this documentation task.

## Staged implementation

| Stage | Work | Exit criteria |
|---|---|---|
| 0 — Documentation | Record comparison, integration plan, routing policy and benchmark protocol | Reviewed documents; no runtime changes |
| 1 — Discovery | Inspect installed OpenCode provider schema and exact AnyModel API documentation | Supported config fields and auth method verified |
| 2 — Isolated smoke test | Add AnyModel to a disposable/test config, not the production config | Plain-text and multi-turn calls pass |
| 3 — Capability tests | Test tools, structured output, streaming, context and errors | Capability matrix completed |
| 4 — Benchmark | Run identical tasks against AnyModel and Beget | Quality, latency, tokens and actual billed cost recorded |
| 5 — Manual routing | Expose AnyModel only to explicitly selected test roles/tasks | No regression in Beget path; fallback remains disabled |
| 6 — Controlled rollout | Enable selected routes with budget caps and rollback procedure | Owner approval and independent QA evidence |
| 7 — Automation | Consider automatic routing/fallback and dashboard cost integration | Separate approved task and measurable acceptance criteria |

## Rollback

1. Disable AnyModel selection in the test profile/router.
2. Preserve sanitized logs and benchmark artifacts.
3. Restore the backed-up local config if a local change was approved and applied.
4. Verify the original Beget model path with a smoke test.
5. Record the rollback commit/config hash and reason.

Rollback must not delete credentials or overwrite unrelated configuration.

## Acceptance criteria for implementation

- Beget configuration and current model IDs remain unchanged.
- AnyModel has a distinct provider namespace and secret source.
- A disposable config passes the smoke test without touching production settings.
- All enabled capabilities have test evidence.
- Usage and billing semantics are known well enough for a defensible estimate.
- Provider errors do not trigger unsafe or silent fallback.
- QA independently confirms the Beget path still works.
- Documentation and model registry show verification status and evidence references.
