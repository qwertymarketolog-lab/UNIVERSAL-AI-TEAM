# Provider Routing Policy

Status: proposed policy; not yet implemented in a runtime router.
Prepared: 2026-12-17

## 1. Principles

1. Route by task capability and verified evidence, not brand preference or catalog presence.
2. Preserve the current provider path until an alternative passes equivalent tests.
3. Prefer the lowest-cost model that meets the task's quality, reliability, context and tool requirements.
4. Treat provider/model capability as a versioned fact with a verification timestamp.
5. Keep selection, authorization and execution separate.
6. Never silently spend beyond a task budget or silently change providers after a material error.

## 2. Capability tiers

| Capability | Typical workload | Minimum evidence |
|---|---|---|
| `routine.fast` | classification, short summaries, simple transformations | correct output, latency and cost measured |
| `coding.fast` | bounded code changes, test generation | code task benchmark, repository tool compatibility, test pass rate |
| `reasoning.general` | multi-step analysis and planning | reasoning benchmark and factuality review |
| `architecture.deep` | system design, trade-off analysis | architecture rubric and independent review |
| `review.independent` | security/code review, QA | independence from implementation context and defect-detection benchmark |
| `multimodal` | image/audio/video understanding | exact modality and format tests |

A model cannot be assigned a capability solely from its name or marketing description.

## 3. Provisional candidate map

This is an evaluation queue, not an active routing table.

| Capability | First candidates to benchmark | Notes |
|---|---|---|
| `routine.fast` | AnyModel DeepSeek V4.1 Flash; AnyModel GLM-5.3 Flash; Beget DeepSeek V4.1 Flash | Compare factuality and billed cost |
| `coding.fast` | AnyModel DeepSeek V4.1 Flash; Beget DeepSeek V4.1 Flash; OpenCode free coding-capable candidate | Tool and patch quality must be tested |
| `reasoning.general` | AnyModel GPT-6 Luna; Beget GPT-6 Luna | Verify exact model revisions and billing |
| `architecture.deep` | AnyModel GPT-6.1 Sol; AnyModel Claude Opus 5.5; existing Beget high-capability candidate | Use only when measured quality warrants cost |
| `review.independent` | Separate model/provider from the implementation agent | Avoid shared failure modes; record independence |

No row above authorizes automatic production routing. Candidate prices are catalog snapshots and are not live verified.

## 4. Routing decision order

For every task:

1. Determine required capability, context size, modalities and tool requirements.
2. Exclude models without verified support for those requirements.
3. Exclude models whose provider is unavailable, over budget or not authorized for the task.
4. Rank remaining candidates by benchmark quality and reliability.
5. Use effective cost and latency as tie-breakers, not as substitutes for quality.
6. Record the selected provider/model and why it was selected.
7. If no candidate meets the minimum threshold, HOLD or ask the owner; do not downgrade silently.

## 5. Fallback rules

Fallback is disabled by default during provider onboarding.

After explicit enablement, fallback is permitted only for a classified transient failure (for example, provider 5xx, connection reset or bounded timeout) and only to a candidate verified for the same capability.

Never fallback automatically for:
- authentication or authorization failure;
- invalid model ID or malformed request;
- context overflow;
- tool-call schema mismatch;
- refusal or policy decision;
- budget exhaustion or payment failure;
- uncertain partial completion of a non-idempotent tool action.

Before retrying, determine whether the original request may have completed. Tool execution must not be duplicated. Preserve the original error, retry decision, and actual final provider/model.

## 6. Budget controls

- Every task has a maximum planned spend or an explicit zero-cost constraint.
- Estimate before execution using verified pricing and conservative token assumptions.
- Set provider-side limits where available; do not rely only on prompt instructions.
- Stop on unexpected usage, price changes, balance errors or repeated retries.
- Record estimated and actual cost separately.
- Reconcile provider-reported billing; do not infer actual cost from token counts alone.
- Require owner approval before raising a task budget or enabling a more expensive route.

## 7. Model/provider verification states

- `UNVERIFIED`: catalog or configuration entry exists, but no current successful call.
- `SMOKE_TESTED`: current basic request succeeded.
- `CAPABILITY_VERIFIED`: required tools/modalities/output modes passed.
- `BENCHMARKED`: comparative quality, latency and billed cost measured.
- `APPROVED`: owner accepted the route for a named capability and budget.
- `SUSPENDED`: route disabled due to regression, billing or security issue.

State transitions require dated evidence. A smoke test does not imply benchmarked or approved.

## 8. Required routing log

Each task execution should record, without secrets:
- task ID and timestamp/timezone;
- capability requested;
- selected provider and exact model ID;
- selection reason and policy version;
- input/output token counts where available;
- estimated and actual cost, currency and source;
- latency and retry/fallback events;
- tool/structured-output result;
- verification state and evidence reference.

## 9. Current operating decision

Until the AnyModel integration benchmark is complete:
- keep existing Beget routes unchanged;
- keep AnyModel in manual evaluation only;
- do not enable automatic fallback;
- use existing free/low-cost routes only where their suitability has already been verified for the task;
- stop paid execution on balance or unexpected-cost errors.
