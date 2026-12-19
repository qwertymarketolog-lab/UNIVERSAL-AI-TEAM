# Integration Registry Core (M1)

A standard-library-only foundation for the UNIVERSAL AI LAB registry.

## Scope

- Validated integration and operation-result models.
- Explicit adapter registration (no automatic import or plugin code execution).
- SQLite persistence for integration snapshots and operation history.
- Discovery, inspection, health checks and guarded start/stop orchestration.
- Deterministic mock adapter for contract tests.

## Minimal use

```python
from integrations.registry_core import AdapterLoader, IntegrationRegistry, RegistryStore
from integrations.registry_core.mock_adapter import MockAdapter

store = RegistryStore("state/integrations.sqlite3")
loader = AdapterLoader()
loader.register(MockAdapter())
registry = IntegrationRegistry(store, loader)
registry.discover("adapter.mock")
print(registry.list())
```

The mock adapter is test-only. It does not launch a process or connect to a real service.

## Safety boundary

Adapter registration is explicit and in-process; this module does not scan directories, import arbitrary plugins, install software, spawn processes, expose network listeners, manage credentials or execute model-generated code. `start` and `stop` call only the registered adapter and update registry state only when the adapter returns a successful result with an explicit matching `data.running` observation. This is not yet a host process supervisor or a security sandbox.

## Verification

From repository root:

```bash
python -m unittest discover -s tests -v
```
