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

Allowed task budgets are 30, 60, 90, and 120 RUB. Select the current limit before starting OpenCode, for example:

```bash
export UAT_TASK_BUDGET_RUB=60
```

The current budget plugin tags requests with the OpenCode `event.sessionID`. It has not been proven that child-agent calls share the root task ID. Consequently these profiles are declarations/configuration only for paid routes. The Model Hub paid execution switch must remain false, and no paid inference is authorized by this feature. A paid agent must stop with HOLD if root task identity, price, availability, or budget admission is uncertain.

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

## What is and is not verified

- Automated tests validate all 48 agent declarations, all 42 specialist model mappings, provider namespace rewriting, FREE-only routing, free Auditor policy, budget values, delegation boundaries, and collision handling.
- OpenCode runtime loading and interactive team selection still require verification on the target OpenCode 2.6.4 installation.
- Root task ID propagation across child sessions is unverified. Shared team-wide budget enforcement is therefore HOLD.
- Live Beget price and availability are not verified by this configuration. Paid execution remains disabled.
