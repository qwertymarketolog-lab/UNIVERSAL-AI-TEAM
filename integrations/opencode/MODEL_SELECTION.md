# Six-Level Model Selection

Pure planning layer for the existing six-level team configuration.

## Safety contract
- Reads the existing `config/model-routing.json`; does not replace it.
- Classification selects the highest matching complexity level.
- Critical risk flags always force level 6.
- Model candidates are considered in configured order.
- A model is selectable only when runtime inventory says active and pricing is exactly `verified_free`.
- Unknown availability, unknown pricing, inactive models and paid models are skipped/denied.
- Required capabilities must be present in the runtime inventory.
- The returned plan is `PLAN_ONLY`; it never launches OpenCode or a subagent.
- Paid inference remains disabled in `build_team_route`.

## Runtime inventory contract
The caller must supply `Mapping[str, ModelRuntime]` built from a fresh, trusted runtime probe and pricing evidence. Do not derive `verified_free` from a model ID suffix or a static catalog. This first implementation intentionally has no provider/network probe.

## Test
```bash
python -m unittest discover -s tests/opencode -p 'test_model_selection.py' -v
```
