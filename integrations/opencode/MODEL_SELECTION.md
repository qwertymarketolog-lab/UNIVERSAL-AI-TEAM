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

## Lead target: SOL 6.2

The existing project target is recorded as `beget/gpt-6.2-sol` in `config/model-routing.json`. It is a declared candidate only. It is not runtime-verified and is not selectable by this free-only selector because its pricing status is paid. The selector will continue choosing an active, verified-free Lead candidate. No paid call or automatic paid fallback is enabled.
