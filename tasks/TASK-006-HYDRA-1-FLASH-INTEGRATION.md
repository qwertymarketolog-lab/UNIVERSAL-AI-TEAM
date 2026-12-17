# TASK-006 — Hydra 1 Flash Integration & UAT Multi-Agent Evolution

## Owner decision

Proceed with integrating Perplexity Hydra 1 Flash into UNIVERSAL-AI-TEAM (UAT), subject to technical verification and staged acceptance. This task authorizes repository implementation within the local UAT integration project scope described below. It does not authorize paid inference, cloud/GPU purchases, external account changes, global OpenCode configuration edits, service restarts, or public network exposure.

## Objective

Evaluate and integrate Hydra 1 Flash as an optional research/coordination capability in the existing UAT architecture. Preserve UAT as the control plane. Hydra must not replace or fork the existing Dispatcher, Model Hub, provider policy, Sleepytoken adapter, or team profiles.

Official starting references supplied by the owner:
- https://github.com/perplexityai
- https://huggingface.co/perplexity-ai
- https://r2cdn.perplexity.ai/research/perplexity-hydra-1-flash.pdf
- https://perplexity.ai/hub/blog/hydra-1-flash

Architect MUST locate and verify the exact official Hydra repository, model card, license, release artifacts, supported inference/runtime interfaces, and hardware requirements. Do not assume the social post's claims, model identifier, parameter count, quantization, or API compatibility without primary-source evidence.

## Non-negotiable UAT architecture

- OpenCode remains the user-facing UI/CLI.
- UAT Model Hub remains the single model catalog and provider registry.
- Existing UAT Dispatcher remains the only task execution coordinator.
- Existing provider_policy admission remains mandatory for all provider/model execution.
- Sleepytoken continues through the existing UAT adapter/bridge; no direct provider bypass.
- Preserve three independent routes: UAT-OPENCODE, UAT-ANYMODEL, UAT-BEGET.
- Preserve FREE-5 (L1-L5), BEGET-6 (L1-L6), existing role/model mappings, and fixed Auditor model opencode/nemotron-3.5-lightning-free.
- No automatic paid fallback. Unknown price/quota/availability remains fail-closed.
- No second Dispatcher, Router, Model Hub, task queue, or competing agent orchestrator.
- Hydra must be optional and isolated behind an explicit adapter/integration boundary. Existing UAT workflows must continue when Hydra is absent or disabled.

## Phase A — Read-only technical verification (mandatory first)

1. Inspect the official Hydra repository and model card; establish canonical repository URL and release/tag/commit.
2. Verify license and commercial/use restrictions from the actual license text.
3. Identify architecture: base model, parameter count, MoE details if documented, weight format, context window, supported tool/function calling, structured output, streaming, and inference servers.
4. Verify whether Hydra is a standalone model, a multi-agent runtime/harness, training code, or a combination. Separate model capabilities from orchestration/harness capabilities.
5. Verify the paper's benchmark claims and methodology; record limitations and reproducibility requirements.
6. Estimate VRAM/RAM/storage and supported GPU configurations from official artifacts. Do not download large weights during this phase.
7. Determine whether the official runtime can be integrated through an OpenAI-compatible endpoint or requires a dedicated adapter.
8. Compare Hydra's coordination loop with UAT Dispatcher, shared execution contracts, task service, and existing agent orchestration. Identify reusable concepts without duplicating control-plane responsibilities.
9. Record all unknowns explicitly.

Deliverable: evidence-backed Phase A report with source URLs, exact revisions, license, requirements, integration options, risks, and a go/no-go recommendation.

## Phase B — UAT integration design

Only after Phase A review:
1. Propose a HydraAdapter or equivalent provider/runtime adapter under the existing Model Hub/agent integration architecture.
2. Define explicit task contract, request/response normalization, timeout/cancellation, bounded concurrency, resource limits, health checks, and safe failure behavior.
3. Keep task ownership, authorization, retries, audit, and execution lifecycle in the existing UAT Dispatcher.
4. Treat Hydra subagents as internal workers, not as independent UAT Dispatchers.
5. Preserve provenance for each delegated subtask and returned result.
6. Require deterministic limits for maximum agents, depth, tokens, wall-clock time, and context size.
7. Require human approval for any paid inference or external resource consumption.
8. Specify how Hydra is represented in the unified Model Hub catalog; do not register an unverified endpoint or claim free pricing.
9. Define feature flags and a clean disable/rollback path.

Deliverable: design decision record and testable acceptance criteria.

## Phase C — Implementation (only after Phase A/B review)

Implement the smallest safe integration:
- no changes to global OpenCode config;
- no provider credential copying into source, logs, browser, or test fixtures;
- no new public listener or remote access;
- no direct model/provider calls from the frontend;
- no changes to existing profile mappings or Auditor;
- no paid inference, GPU provisioning, or model-weight downloads without separate explicit owner approval;
- no service restart/deployment without separate explicit owner approval.

Use mocks/local fixtures for tests. Keep Hydra disabled by default until the owner explicitly enables it after acceptance.

## Phase D — Validation

Required tests:
- adapter contract and request/response normalization;
- Dispatcher remains the sole execution coordinator;
- no recursive dispatch or duplicate task queue;
- bounded subagent count/depth/concurrency;
- cancellation, timeout, partial failure, and malformed output handling;
- provider policy and fail-closed admission;
- no paid fallback;
- no secret leakage;
- feature-disabled behavior identical to current UAT behavior;
- catalog consistency across Model Hub API and Dashboard;
- FREE-5/BEGET-6 mappings and Auditor invariant unchanged;
- existing relevant test suites and git diff --check.

Run focused tests first, then relevant full suites. Report exact commands, counts, failures, and whether results are fresh.

## Repository and change preservation

Before any modification:
- capture branch, HEAD, staged/unstaged/untracked status, and diff summaries;
- preserve every pre-existing dirty/staged/untracked change;
- do not use git reset, git clean, git checkout, git stash, or destructive operations;
- do not commit or push local project-repository changes unless separately authorized;
- do not overwrite existing user work;
- keep changes limited to TASK-006 scope.

## Acceptance gates

1. Phase A report establishes official artifacts, license, hardware, runtime and actual integration shape.
2. Phase B design demonstrates Hydra complements rather than replaces UAT Dispatcher.
3. Phase C implementation is isolated, optional, disabled by default, and tested.
4. Phase D tests pass with exact evidence.
5. Existing routes, profiles, model catalog, security controls, and task execution continue unchanged when Hydra is disabled.

## Required final report

Return:
- canonical official repository/model-card URLs and pinned revision;
- verified license and use constraints;
- verified hardware/runtime requirements;
- clear distinction between model and multi-agent harness;
- architecture decision and files changed;
- exact test results and any flaky/unresolved failures;
- operational status (not started / implemented / locally tested / live verified);
- explicit HOLD items and owner approvals still required.

## Initial execution instruction

Start with Phase A read-only verification. Do not begin Phase C implementation until the Phase A findings and Phase B design are reported and reviewed. This task is an integration commitment, not permission to make unverified assumptions or bypass UAT governance.
