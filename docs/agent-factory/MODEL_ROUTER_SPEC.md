# Model Router Specification

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Purpose

Model Router selects an eligible model and execution runtime for a task based on capability, verified availability, quality evidence, latency, context limits, cost and policy. It must be provider-agnostic.

## 2. Inputs

- task type, complexity and risk class;
- role contract and tool requirements;
- required context size and modality;
- verified provider/model availability;
- tool calling and structured-output support;
- measured task success, review defect rate and latency;
- current price source, currency and timestamp;
- account/project budget and remaining quota;
- data residency, privacy and provider restrictions;
- fallback eligibility.

## 3. Routing policy

1. Filter out models that fail hard capability, policy or availability requirements.
2. Estimate cost from current verified pricing and expected input/output/tool usage.
3. Rank remaining candidates using task-specific quality, cost, latency and reliability evidence.
4. Select the least expensive candidate that meets the task's quality and capability constraints, unless policy specifies otherwise.
5. Record alternatives and reason for selection.
6. Stop or request approval when no eligible model remains.

Do not infer API access from catalog presence, UI subscription or a model name. Verify exact model ID, endpoint, tool support and current pricing. Do not fabricate prices or quality scores.

## 4. Quality evidence

Track by task class and role:
- acceptance pass rate;
- defects found by independent review;
- escaped defects;
- rework iterations;
- successful task cost;
- latency and timeout rate;
- schema/tool-call reliability;
- confidence interval and sample size.

Small samples must be labelled provisional. Avoid treating correlated repeated trials as independent observations. GPT Arena evidence may inform routing only after checking methodology, recency and relevance to the task.

## 5. Failover

Fail over only for eligible transient provider errors, rate limits or unavailable models. Preserve original attempt and exact error. Re-evaluate budget and capabilities before switching. Never fail over around a policy denial, approval requirement or quota limit. Do not duplicate non-idempotent operations.

## 6. Cost controls

Before dispatch, estimate worst-case and expected cost. Enforce per-call, per-job, per-task, per-project and tenant/user limits. Stop before exceeding the tightest applicable remaining limit. Reconcile actual provider usage after each attempt. Unknown pricing or missing usage telemetry triggers a conservative policy or BLOCKED state.

## 7. Audit record

Persist candidate set, eligibility decisions, selected provider/model/runtime, model version, pricing source and timestamp, estimate, hard cap, fallback chain, actual usage and routing-policy version.

## 8. Non-goals

The Router does not autonomously purchase plans, create credentials, increase limits, or grant a model additional tools. It does not treat model consensus as verification.
