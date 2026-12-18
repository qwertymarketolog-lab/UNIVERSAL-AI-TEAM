# Six UAT OpenCode Teams

This feature declares six selectable OpenCode primary agents and 42 profile-specific specialists (48 agents total).

## Profiles

| Profile | Primary agent |
|---|---|
| FREE | `uat-team-free` |
| ECONOMY | `uat-team-economy` |
| ARCHITECT | `uat-team-architect` |
| DEVELOPER | `uat-team-developer` |
| QA | `uat-team-qa` |
| PREMIUM | `uat-team-premium` |

Each primary delegates only to its own six non-lead specialists. The corresponding `uat-<profile>-lead` is also declared as a specialist so all seven source roles are represented. Beget source IDs are rewritten to the OpenCode provider namespace `uatmodelhub/beget/<model>`; no agent points directly at a `beget/` provider.

## Auditor policy

The existing dual-team policy requires the Auditor to remain on `opencode/nemotron-3.5-lightning-free`. The six-profile source is therefore required to use that same model for all six Auditor assignments. The installer refuses a routing file that violates this invariant; it does not silently rewrite model assignments.

## Budget and execution status

Allowed task budgets are 30, 60, 90, and 120 RUB. The default is 60 RUB; override it before starting OpenCode when needed:

```bash
# Optional: choose another supported limit
# export UAT_TASK_BUDGET_RUB=30
```

The budget plugin now resolves each request's OpenCode session ancestry through `ctx.session.get()` and uses the top-level session ID as the shared budget-ledger key. Child and nested-child sessions therefore resolve to the same root session ID. If a lookup fails, a cycle is found, or ancestry exceeds the depth limit, the plugin removes `x-uat-task-id`; the paid gateway then rejects the request because `metadata.task_id` is missing. It must never fall back to the child session ID.

This is a code-level implementation with static regression coverage, not yet a live runtime proof on the owner's OpenCode 2.6.4 installation. The Model Hub paid execution switch must remain false until the plugin is installed, child/nested-child behavior is verified with a local non-billed test provider or equivalent gateway fixture, and shared budget accounting is independently demonstrated. No paid inference is authorized by this feature.

Fallback is not a second paid route. The existing gateway may use only its configured allowlisted OpenCode free fallback when enabled; no paid model retry is permitted.

## Install on Kali

Update the feature branch, then preview:

```bash
python3 scripts/install_uat_team_profiles.py
```

Apply only after reviewing the generated agent list and ensuring the local `uatmodelhub` provider is configured:

```bash
python3 scripts/install_uat_team_profiles.py --apply
```

The installer backs up the existing config, refuses agent-name collisions, preserves existing provider/model settings, validates JSON, and writes atomically. It does not change system services or enable paid inference.

## Beget catalog and routing boundary

The `UAT-BEGET-6` profile is currently declared but its `paid_models_enabled` switch is false; the team switch now enforces that flag even when a caller passes paid approval. It will be enabled only after live catalog, price, root-session budget, and no-charge routing checks pass.

The OpenCode Dispatcher policy in `integrations/opencode/provider_policy.py` intentionally remains free-only: it admits verified-free OpenCode models and zero-priced AnyModel entries. It is not the paid Beget execution path. Paid Beget requests must go through the Model Hub gateway, which owns provider credentials, live catalog admission, explicit paid authorization, and the task budget. The default provider preference is therefore OpenCode only; selecting the BEGET profile is an explicit choice.

Beget documents `GET https://api-llm.beget.com/v1/models` as the source of current model IDs and prices and warns that the catalog and prices can change. Do not treat the checked-in model roster or marketing-page prices as runtime billing evidence. To inspect the authenticated live catalog without sending an inference request or printing the API key, run:

```bash
python3 scripts/inspect-beget-catalog.py
```

The inspector reads `BEGET_AI_API_KEY` from the process environment or `/root/.config/opencode/server.env`, then prints sanitized model IDs and pricing-related metadata only. The returned schema must be reviewed before wiring a price parser. Until every selected model has an exact active catalog entry with verified RUB input/output rates, paid execution stays disabled.

## What is and is not verified

- Automated tests validate all 48 agent declarations, all 42 specialist model mappings, provider namespace rewriting, FREE-only routing, free Auditor policy, budget values, delegation boundaries, and collision handling.
- OpenCode runtime loading and interactive team selection still require verification on the target OpenCode 2.6.4 installation.
- Root task ID propagation across child sessions is unverified. Shared team-wide budget enforcement is therefore HOLD.
- Live Beget price and availability are not verified by this configuration. Paid execution remains disabled.
