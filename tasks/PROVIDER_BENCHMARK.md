# Provider Benchmark — AnyModel vs Beget

Status: protocol defined; benchmark NOT RUN.
Prepared: 2026-12-17

## Objective

Compare provider/model combinations on the same tasks and distinguish quality, reliability, latency, token usage and actual billed cost.

## Test matrix

Run each prompt against each candidate at least three times where deterministic comparison is not possible. Record model ID and provider revision exactly.

| Workload | Expected evaluation |
|---|---|
| Short factual QA | correctness, unsupported claims, concise response |
| Long-context synthesis | retrieval fidelity, omissions, context handling |
| Code change | patch correctness, tests, scope discipline |
| Debugging | root-cause accuracy, reproducible diagnosis |
| Tool/function calling | schema validity, correct tool selection, safe arguments |
| Structured JSON | schema conformance, parse success |
| Instruction adherence | constraints, refusal behavior, format fidelity |

## Candidate set

Start with the following user-supplied catalog candidates, subject to model-ID verification:

- AnyModel: DeepSeek V4.1 Flash
- AnyModel: GLM-5.3 Flash
- AnyModel: GPT-6 Luna
- AnyModel: GPT-6.1 Sol
- AnyModel: Claude Opus 5.5
- Beget: DeepSeek V4.1 Flash 1017
- Beget: GLM 5.3 Flash
- Beget: GPT-6 Luna
- Beget: GPT-6.1 Sol
- Beget: Claude Opus 5.5

Do not assume similarly named models are identical across providers.

## Controls

- Same prompt, system instructions, context, tool schemas and output limits.
- Fresh session per independent run; document sampling parameters.
- No secrets or private production data in benchmark prompts.
- Use a disposable/test configuration.
- Do not allow model outputs to trigger production tools or mutations.
- Randomize candidate order where practical.
- Preserve sanitized request/response artifacts and exact timestamps.

## Metrics

| Metric | Definition |
|---|---|
| Task success | independently scored acceptance criteria passed |
| Critical error rate | runs with a materially incorrect or unsafe result / total runs |
| Tool success | valid intended tool calls / attempted tool calls |
| Schema success | outputs accepted by the declared schema / structured-output runs |
| Latency | request start to completed response; report median and p95 |
| Tokens | provider-reported input/output/reasoning/cached tokens where available |
| Actual cost | provider-reported charge, with currency and billing source |
| Cost per successful task | actual cost / successful completed tasks |
| Stability | timeout, rate-limit, 5xx and malformed-response rates |

## Scoring

Use task-specific acceptance tests first. For a comparative score, publish the raw metric vector; if a weighted score is required, pre-register weights before running the benchmark. Never hide a critical failure behind an aggregate score.

Suggested default weights for code-oriented tasks (adjust before test execution):
- correctness and tests: 40%;
- scope/instruction adherence: 20%;
- tool-call reliability: 15%;
- security/safety: 15%;
- latency: 5%;
- cost: 5%.

For architecture/reasoning tasks, define a separate rubric and independent reviewers.

## Cost normalization

AnyModel's supplied catalog showed one USD price per 1M tokens, while the Beget registry records separate input/output RUB rates. These cannot be fairly compared until AnyModel confirms billing semantics and a timestamped FX rate is recorded.

Capture:
- provider invoice/usage charge;
- input/output/cached/reasoning token counts;
- currency and FX source/time if converting;
- any minimum charge or additional fee.

Do not substitute estimated token cost for actual billed cost.

## Evidence record template

For each run record:

- benchmark ID:
- date/time/timezone:
- provider:
- exact model ID:
- model revision (if exposed):
- prompt/test case hash:
- config profile (secret-free):
- sampling parameters:
- input/output token counts:
- latency:
- provider-reported charge/currency:
- raw artifact reference:
- acceptance result:
- reviewer:
- limitations:

## Completion gate

Benchmark is complete only when:
- every candidate has a verified exact model ID;
- required test cases have sufficient repetitions;
- raw sanitized artifacts are retained;
- quality scoring is independently reviewed;
- provider billing is reconciled;
- pricing semantics and FX assumptions are explicit;
- recommendation and uncertainty are recorded;
- Beget baseline smoke test still passes.

Until then, result is NOT RUN / NO ROUTING CHANGE.
