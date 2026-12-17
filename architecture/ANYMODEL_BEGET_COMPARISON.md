# AnyModel and Beget — Provider Comparison

Status: preliminary decision input; catalog data is not live-verified.
Prepared: 2026-12-17
Scope: provider selection for the UAT/OpenCode model-routing layer.

## Executive summary

Treat AnyModel as a candidate secondary provider and Beget as an existing provider that remains available as a separately configured route. Do not replace Beget, rewrite the current OpenCode provider configuration, or change the default model based only on catalog prices.

The safe next step is a bounded provider-adapter proof and a reproducible benchmark on an isolated branch/configuration. Production routing remains unchanged until model IDs, API behavior, billing semantics, tool support, latency and quality have been verified.

## Evidence and confidence

| Item | Current evidence | Status |
|---|---|---|
| AnyModel catalog and prices | Catalog supplied by the repository owner in the project conversation | USER-REPORTED / NOT LIVE-VERIFIED |
| AnyModel API compatibility | Described as one OpenAI-compatible API | USER-REPORTED / NOT LIVE-VERIFIED |
| AnyModel balance model | Described as one shared balance | USER-REPORTED / NOT LIVE-VERIFIED |
| Beget model and price snapshot | Existing registry snapshot dated 2026-12-14 | USER-REPORTED / NOT LIVE-VERIFIED |
| Beget DeepSeek smoke test | Earlier terminal output reported a successful generation | HISTORICAL EVIDENCE; not a current availability check |
| Current account balances | No live account evidence in this task | UNKNOWN |

Catalog presence is not proof of API availability, correct model identifiers, current price, successful tool calls or account balance.

## Candidate AnyModel entries

The following values were transcribed from the owner-provided AnyModel catalog. The catalog presented a single USD price per 1 million tokens; it did not provide a verified input/output split in the evidence available for this document.

| Candidate model | Listed price | Listed unit | Intended evaluation role |
|---|---:|---|---|
| DeepSeek V4.1 Flash | $0.0275 | per 1M tokens | low-cost coding, analysis and QA |
| GLM-5.3 Flash | $0.025 | per 1M tokens | low-cost general tasks and QA |
| GPT-6 Luna | $0.0375 | per 1M tokens | general reasoning baseline |
| GPT-6.1 Sol | $0.10 | per 1M tokens | stronger reasoning candidate |
| Claude Opus 5.5 | $0.30 | per 1M tokens | high-quality architecture/review candidate |

These are catalog observations, not verified effective prices. Before cost calculations, confirm whether the listed rate applies equally to input and output tokens, whether cached tokens or reasoning tokens are billed differently, and whether there are additional charges.

## Beget baseline

The existing `registry/MODELS_AND_PROVIDERS.md` contains a dated Beget snapshot with separate input and output prices in RUB per 1M tokens. Examples relevant to the comparison:

| Model | Input RUB / 1M | Output RUB / 1M | Evidence |
|---|---:|---:|---|
| DeepSeek V4.1 Flash 1017 | 4 | 32 | owner-provided inventory dated 2026-12-14 |
| GLM 5.3 Flash | 5 | 10 | owner-provided inventory dated 2026-12-14 |
| GPT-6 Luna | 13 | 63 | owner-provided inventory dated 2026-12-14 |
| GPT-6.1 Sol | 251 | 1254 | owner-provided inventory dated 2026-12-14 |
| Claude Opus 5.5 | 502 | 2507 | owner-provided inventory dated 2026-12-14 |

The Beget values are not live-verified. Do not infer that similarly named models have identical snapshots, capabilities, context windows or model revisions across providers.

## Why a direct price ranking is not valid yet

1. AnyModel is currently represented by one blended/unspecified rate; Beget is represented by separate input and output rates.
2. The catalogs use different currencies (USD and RUB).
3. Exchange-rate timing and conversion fees are unknown.
4. Token accounting may differ (cached input, reasoning tokens, provider-side normalization).
5. Price does not measure output quality, tool-call reliability, latency or context limits.
6. Model names alone do not establish that model revisions are identical.

A fair comparison requires a fixed workload with measured input/output tokens, the provider's actual billed amount, and a recorded FX rate at the time of comparison.

## Provisional positioning

- Keep Beget configured as the current provider path; do not remove or rename it.
- Add AnyModel as a separate provider profile only after a real API smoke test.
- Evaluate low-cost candidates first: DeepSeek V4.1 Flash and GLM-5.3 Flash.
- Include GPT-6 Luna as a general reasoning baseline.
- Reserve GPT-6.1 Sol and Claude Opus 5.5 for tasks where benchmarked quality justifies their higher listed rates.
- Use free models for non-critical audits only when they pass the same reliability checks; "free" is not equivalent to reliable or suitable.

## Decision gate

AnyModel may move from CANDIDATE to VERIFIED only after all of the following are recorded:

- exact base URL and exact model IDs, with secrets excluded;
- successful plain-text request;
- successful multi-turn/context request;
- successful structured output if required;
- tool/function-call test if the UAT role needs tools;
- timeout, rate-limit, error and retry behavior;
- measured input/output token counts and provider-reported charge;
- balance and billing semantics checked in the provider account;
- latency and quality benchmark against Beget using identical prompts;
- evidence timestamp, test environment and sanitized raw response.

Until then, status is CANDIDATE / HOLD FOR PRODUCTION ROUTING.
