# Models and Providers Registry

## Source and verification status

Initial snapshot transcribed from the local file `/root/AI-TEAM/LLM-INVENTORY.md`, reported as updated 2026-12-14. The inventory is user-provided local evidence, not an independent live provider check. Catalog presence, configured provider entries, successful generation tests and current account balance are separate facts.

Last inventory snapshot: 2026-12-14.
OpenCode version reported: 1.19.6.
OpenCode config path reported: `/root/.config/opencode/opencode.json`.
Secret values are intentionally excluded.

## OpenCode model IDs reported as available

### OpenCode free catalog

- `opencode/big-pickle`
- `opencode/deepseek-v4.1-flash-free`
- `opencode/flint-v1.1-free`
- `opencode/hy4-flash-free`
- `opencode/iceman-free`
- `opencode/mimo-v2.6-flash-free`
- `opencode/muse-ember-1.1-free`
- `opencode/nemotron-3.5-lightning-free`
- `opencode/nemotron-3.5-super-vl-free`
- `opencode/subq-savant-1.4-free`
- `opencode/tidepool-alpha-free`

### Beget models reported as configured in OpenCode

- `beget/claude-opus-5.5`
- `beget/claude-sonnet-5.5`
- `beget/deepseek-v4-pro-0813`
- `beget/gpt-6.2-astra`

Configured does not mean currently callable; re-test before assigning production work.

## Beget catalog price snapshot

Prices below are RUB per 1 million tokens, copied from the user-provided 2026-12-14 inventory. They are not live-verified and must be checked with the provider before budgeting or routing.

| Model | Input RUB | Output RUB |
|---|---:|---:|
| Claude Fable 5.1 | 1254 | 6266 |
| Claude Haiku 5.5 | 13 | 63 |
| Claude Opus 5 | 627 | 3133 |
| Claude Opus 5.5 | 502 | 2507 |
| Claude Sonnet 5 | 251 | 1254 |
| Claude Sonnet 5.5 | 251 | 1254 |
| DeepSeek V4 Pro 0813 | 67 | 200 |
| DeepSeek V4.1 Flash 1017 | 4 | 32 |
| Gemini 3.1 Flash Lite Preview | 32 | 188 |
| Gemini 3.1 Pro Preview | 303 | 1818 |
| Gemini 3.5 Flash-Lite | 38 | 314 |
| Gemini 3.8 Flash | 94 | 470 |
| Gemini 4 Hydrogen | 182 | 909 |
| Gemini 4 Neon | 364 | 1818 |
| GLM 5.2 | 64 | 199 |
| GLM 5.3 | 68 | 214 |
| GLM 5.3 Flash | 5 | 10 |
| GPT-6 Astra | 1254 | 6266 |
| GPT-6 Luna | 13 | 63 |
| GPT-6.1 Sol | 251 | 1254 |
| GPT-6.2 Astra | 970 | 4847 |
| GPT-6.2 Sol | 243 | 1212 |
| Grok 4.20 | 152 | 303 |
| Grok 4.7 | 243 | 727 |
| Kimi K2.6 | 121 | 509 |
| Kimi K3 | 364 | 1818 |
| Llama 4 Maverick | 43 | 122 |
| MiniMax M3 | 28 | 107 |
| Qwen3 Coder Next | 15 | 97 |
| Qwen3.7 Max | 179 | 537 |
| Qwen3.8 Max | 243 | 727 |
| Qwen4 Max | 173 | 518 |
| Text Embedding 3 Large | 17 | 0 |
| Text Embedding 3 Small | 17 | 0 |

## Agent configuration snapshot

Reported from the local inventory; live configuration has not yet been re-read in this audit.

| Agent | Reported model | Role |
|---|---|---|
| Lead | `beget/deepseek-v4-pro-0813` | Coordination |
| Architect | `beget/claude-opus-5.5` | Architecture |
| Designer | `beget/claude-sonnet-5.5` | UX/UI |
| Coder | `beget/deepseek-v4-pro-0813` | Development |
| Build | `default` | Built-in |

Reported delegation: Lead can delegate to Architect, Designer and Coder; specialists do not delegate further.

## Reported test evidence

- `beget/deepseek-v4-pro-0813`: successful generation test reported.
- `beget/claude-opus-5.5`: successful generation test reported.
- `opencode/deepseek-v4.1-flash-free`: reported tested on a QA plan.
- Architect via Task: reported `Insufficient balance` errors.
- Lead → Coder: reported successful plan delegation.

These are historical test reports, not a guarantee of current availability or balance.

## Cost/account snapshot

The local inventory reports total Beget spend of 446.29 RUB and 2 of 25 API keys created. This is a dated user-provided snapshot, not a live account reading.

## Routing policy

- Audits, reviews and initial QA: use approved free models where suitable.
- Implementation and substantial engineering: use approved paid models.
- Never route work based only on a model's presence in a catalog.
- Before approval for an agent role, verify exact model ID, real API call, tool/function support, context limits, latency, pricing and available balance.
- Record verification timestamp, test type, result and source.
- Never store API keys, bearer tokens or other authentication material here.
- Back up configuration before any change; do not modify global OpenCode configuration without explicit approval.


## AnyModel catalog snapshot — 2026-12-17

Source: catalog supplied by the repository owner in the project conversation. This is not a live provider check.

The owner-provided catalog describes one OpenAI-compatible API, one shared balance and a single USD price per 1 million tokens. Billing semantics (input/output split, cached tokens, reasoning tokens, minimum charges and other fees) have not been independently confirmed.

| Candidate model | Listed price | Listed unit | Status |
|---|---:|---|---|
| DeepSeek V4.1 Flash | $0.0275 | per 1M tokens | CANDIDATE / UNVERIFIED |
| GLM-5.3 Flash | $0.025 | per 1M tokens | CANDIDATE / UNVERIFIED |
| GPT-6 Luna | $0.0375 | per 1M tokens | CANDIDATE / UNVERIFIED |
| GPT-6.1 Sol | $0.10 | per 1M tokens | CANDIDATE / UNVERIFIED |
| Claude Opus 5.5 | $0.30 | per 1M tokens | CANDIDATE / UNVERIFIED |

Do not compare these values directly with Beget RUB input/output rates until AnyModel billing semantics and a timestamped FX source are recorded. Exact API model IDs, base URL, current prices, tool support, context limits, latency, balance and successful calls remain UNKNOWN until tested.

Integration decision: evaluate AnyModel as a separate provider namespace. Keep Beget configuration and current routing unchanged. See:
- `architecture/ANYMODEL_BEGET_COMPARISON.md`
- `architecture/AI_PROVIDER_INTEGRATION_PLAN.md`
- `architecture/PROVIDER_ROUTING_POLICY.md`
- `tasks/PROVIDER_BENCHMARK.md`
