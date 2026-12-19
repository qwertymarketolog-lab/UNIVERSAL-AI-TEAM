# UNIVERSAL AI LAB — Integration Registry & Adapter Contract

**Status:** normative adapter contract v1; aligned to M1/M2 implementation; pending PR #11 integration  
**Operating principle:** local-first; cloud integrations are optional.  
**Scope:** independent dashboard, applications, model runtimes/providers, models, tool servers, benchmark suites and project connectors.

## 1. Core architectural decision

The dashboard is an independent control plane. Hermes, OpenCode, other AI applications, model runtimes and tools are connected components; none is the mandatory platform core.

The owner uses one dashboard and selects one of three work modes:
- **Unified AI LAB** — all enabled capabilities in one workspace.
- **Benchmark + Agent Lab** — model/agent evaluation and benchmark workflows foregrounded.
- **AI Development Team** — repositories, role-based agents and development workflows foregrounded.

These are dashboard presets, not separate installations. Switching modes must not duplicate or reset integrations, credentials, model inventory, task history or evidence.

Keep resource types distinct:
- **Application** — an AI agent/developer application (Hermes, OpenCode, etc.).
- **Model runtime/provider** — a local or optional remote service exposing models (llama.cpp server, OpenAI-compatible endpoint, etc.).
- **Model** — a model ID exposed by a provider/runtime.
- **Tool server** — MCP or another tool endpoint.
- **Benchmark** — a suite/runner (Code_zamery).
- **Project connector** — Git repositories and other project sources.

One application may use multiple providers and tool servers. One provider may expose multiple models. Do not collapse all resource types into a generic plugin.

## 2. Dashboard navigation

1. Overview — service health, recent operations, resource usage and failures.
2. Applications — discover, install, connect, configure, start/stop and inspect logs.
3. Models — providers/runtimes, discovered model IDs, health and assignments.
4. Tools — MCP/tool servers, discovered tools, allowlists and permissions.
5. Benchmarks — suites, runs, raw evidence, results and comparisons.
6. Agents & Teams — roles, agent profiles, task routing and team presets.
7. Projects — repositories, workspaces, branches and access scopes.
8. Security — approvals, permission profiles, sandbox, secrets and audit history.

The dashboard must be useful with local components only. Remote providers are opt-in and must be visibly identified as remote.

## 3. Registry record and state model

Each integration has a stable ID and versioned record. Example:

```json
{
  "id": "app.opencode",
  "type": "application",
  "display_name": "OpenCode",
  "adapter_id": "adapter.opencode",
  "adapter_version": "1.0.0",
  "integration_version": null,
  "install_state": "unknown",
  "connection_state": "unknown",
  "runtime_state": "unknown",
  "health_state": "unknown",
  "origin": "local",
  "endpoint": null,
  "capabilities": [],
  "permissions_profile": "default-deny",
  "last_check_at": null,
  "last_error": null
}
```

Required identity fields: `id`, `type`, `display_name`, `adapter_id`, `adapter_version`.

State enums (Registry Core v1):
- install: `not_found | not_installed | installing | installed | update_available | uninstalling | failed | unknown`
- connection: `disconnected | connecting | connected | degraded | failed | unknown`
- runtime: `stopped | starting | running | stopping | crashed | unknown`
- health: `healthy | degraded | unhealthy | unknown`
- origin: `local | remote | bundled | project`

`not_found` is a scoped discovery result: the resource was not found by the particular adapter lookup (for M2 application discovery, the executable was absent from the inspected PATH). It is not proof that the application is uninstalled from the host. `not_installed` is reserved for an authoritative installation-state check. Do not silently substitute one for the other.

Unknown is a valid state. A process existing does not prove application health; a successful install does not prove connection; a successful connection does not prove model availability. Failed or malformed health observations must invalidate stale health/connection observations to `unknown`, not manufacture `unhealthy`.

## 4. Versioned adapter contract

Adapters are independent of dashboard UI and global application state. ADR-0011 requires versioned adapters, capability-driven controls, explicit unsupported states and auditable operations. The following is the **normative Python interface implemented by M1 Registry Core v1 and consumed by M2 discovery**. It supersedes the earlier draft signatures in this document.

The protocol is intentionally explicit and in-process for this initial slice. Adapter registration is allowlisted; the loader does not scan paths, dynamically import modules or execute arbitrary plugins.

```python
from typing import Any, Protocol, runtime_checkable

from integrations.registry_core.models import IntegrationRecord, OperationResult


@runtime_checkable
class IntegrationAdapter(Protocol):
    adapter_id: str
    adapter_version: str
    supported_types: frozenset[str]

    def detect(self, context: dict[str, Any]) -> list[IntegrationRecord]: ...
    def inspect(self, integration_id: str) -> dict[str, Any]: ...
    def validate_config(self, config: dict[str, Any]) -> OperationResult: ...
    def connect(self, integration_id: str, config: dict[str, Any]) -> OperationResult: ...
    def health_check(self, integration_id: str) -> OperationResult: ...
    def capabilities(self, integration_id: str) -> tuple[str, ...]: ...
    def start(self, integration_id: str) -> OperationResult: ...
    def stop(self, integration_id: str) -> OperationResult: ...
    def get_logs(
        self, integration_id: str, cursor: str | None = None
    ) -> dict[str, Any]: ...
```

Interface rules:
- `detect` returns validated `IntegrationRecord` objects, not unvalidated dictionaries.
- `validate_config`, `connect`, `health_check`, `start` and `stop` return `OperationResult`.
- `capabilities` returns a tuple of capability identifier strings.
- `inspect` and `get_logs` return structured dictionaries. They are read/query results, not mutation-result envelopes.
- `supported_types` is a `frozenset[str]`; adapter identity and version are non-empty strings.
- All methods above are required by the v1 protocol/loader. If an operation is not supported, the adapter returns an explicit `OperationResult(status="unsupported", ...)` (or an explicit unsupported read result for `get_logs`); it must not emulate the operation through a shell fallback.
- The adapter must advertise only capabilities it actually implements. A method being present in the protocol does not mean the capability is available.

### OperationResult v1

The implemented result model is:

```python
@dataclass(frozen=True, slots=True)
class OperationResult:
    status: str
    operation_id: str
    observed_at: str = field(default_factory=utc_now)
    data: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    error: str | None = None
    evidence_refs: tuple[str, ...] = field(default_factory=tuple)
```

The serialized envelope contains exactly these fields: `status`, `operation_id`, `observed_at`, `data`, `warnings`, `error`, `evidence_refs`. The model supplies defaults for optional observation data, warnings, error and evidence references. Allowed status values are `success | partial | error | unsupported | needs_approval`; an `error` result must include an error message. Adapter output is untrusted and must be validated before state is persisted.

A submitted command is not success: the adapter must verify the resulting state. A failed, malformed or inconclusive health observation must not preserve stale healthy/connected claims; M2.1 resets health and connection to `unknown`.

### Capability and extension rules

M1 v1 has a fixed protocol surface. Future capabilities such as `install`, `uninstall`, `update`, `discover_models`, `assign_model`, `list_tools`, `assign_tools`, `read_permissions`, `configure_permissions`, `metrics` and `attach_project` are **future extension points**, not methods guaranteed by this v1 Protocol. They require a separately versioned interface/extension contract before implementation. Capability identifiers alone must never be treated as proof that a callable operation exists.

M2's read-only discovery adapter advertises only `discovery.read`. Its configuration, connection, start and stop methods return `unsupported`; discovery does not install, authenticate, configure, start or stop applications. Its partial health result reports only the limits of discovery and is not proof of application health.

## 5. Capability identifiers

The dashboard renders controls from adapter capabilities, not hard-coded application names.

Examples:
- `lifecycle.detect`, `lifecycle.install`, `lifecycle.start`, `lifecycle.stop`, `lifecycle.update`
- `connection.validate`, `connection.health_check`
- `models.discover`, `models.select`, `models.assign`
- `tools.discover`, `tools.assign`
- `permissions.read`, `permissions.configure`
- `logs.read`, `metrics.read`
- `projects.attach`, `tasks.submit`

The identifiers below are a shared vocabulary/examples, not a claim that every operation is implemented in Registry Core v1. An adapter advertises only capabilities it currently supports; the v1 callable surface and future extension boundary are defined in Section 4.

Each adapter documents version constraints, supported operations, required permissions and known limitations.

## 6. Model and tool assignments

Model reference is provider-scoped:

```json
{"runtime_id":"runtime.llamacpp.local","model_id":"exact-id-reported-by-runtime"}
```

Tool reference is server-scoped:

```json
{"server_id":"tool.mcp.example","tool_id":"exact-tool-name-reported-by-server"}
```

Do not assume every application supports dynamic model switching or MCP. Assignment requires adapter support, explicit permission, a configuration operation and a subsequent verification check. Secrets are referenced by secret ID; raw keys never enter registry records, logs or dashboard output.

## 7. Permissions and execution safety

Default deny. Grant permissions per integration and capability, scoped to explicit resources.

Permission classes:
- `metadata_read`
- `network_local`
- `network_remote` (disabled by default)
- `filesystem_read`, `filesystem_write` (named workspace roots only)
- `process_start`, `process_stop` (registry-managed process identities only)
- `model_use`, `tool_use`
- `repository_read`, `repository_write` (scoped repositories)
- `code_execute_sandbox`
- `secrets_use` through a secret broker

Install, uninstall, update, granting write access, remote exposure and code execution require explicit approval. Model-generated code must never execute directly on the host. Execution requires an unprivileged isolated sandbox, scoped workspace, resource/time limits and no network by default. If sandbox enforcement is unavailable, execution is blocked as HOLD.

## 8. Lifecycle and evidence

1. Discover only approved paths and known endpoints; report evidence.
2. Inspect version, executable/service path, configuration location and capabilities.
3. Validate and connect without exposing credentials.
4. Run protocol/capability health checks.
5. Start/stop only a process or service identity owned by the registry.
6. Discover and assign models/tools only when supported; verify assignments.
7. Publish state changes, logs, metrics and errors to the dashboard.

Every operation records operation ID, timestamp, actor, target, requested action, approval reference, outcome and evidence references. Long operations are jobs; the UI must not optimistically show success.

## 9. Initial integration catalogue

These are candidates, not claims about current host installation or readiness:

| Component | Resource type | Adapter responsibility |
|---|---|---|
| Hermes | application | detect, inspect, connect, health, lifecycle where safely supported |
| OpenCode | application | detect, inspect, connect, health, model/provider configuration where supported |
| Other AI applications | application | capability-based adapters; no vendor-specific assumptions in core |
| llama.cpp server | model runtime | endpoint/process discovery, health, model listing, managed lifecycle |
| OpenAI-compatible endpoints | provider/runtime | endpoint/auth validation, model listing where supported; remote opt-in |
| MCP servers | tool server | discovery, connection, tool allowlist and per-tool permissions |
| Code_zamery | benchmark | register suite, launch through sandbox runner, collect logs/results |
| Git repositories | project connector | attach repository and scope read/write operations |

Actual installed/available status must be discovered on the user's Linux host. Do not infer it from historical notes.

## 10. Code_zamery boundary

Register Code_zamery as a benchmark adapter, not a general application. The portable entry point documented in the supplied archive is `test_my_model.py`, using an OpenAI-compatible API. The archive describes `run_code_bench.py` as Windows/NVIDIA-specific and warns that agent code execution is not sandboxed.

First integration target: a Linux-safe wrapper around the portable runner inside an isolated execution environment. Preserve the original archive; work from a separate copy. Keep raw logs/artifacts separate from parsed verdicts. Missing, stale or interrupted evidence is HOLD/INCONCLUSIVE, never PASS.

## 11. Dashboard status vocabulary

- `READY` — required health checks passed with fresh evidence.
- `DEGRADED` — usable but one or more checks failed.
- `STOPPED` — intentionally not running.
- `FAILED` — operation or health check failed with evidence.
- `HOLD` — unsafe, stale, incomplete or conflicting state; action blocked.
- `UNKNOWN` — insufficient evidence.

Show installed version, connection/runtime/health state, selected model, assigned tools, permission profile, resource metrics where observable, last operation, last error and logs. No synthetic PASS.

## 12. Dashboard API surface

Suggested REST semantics (transport may differ):
- `GET /api/v1/integrations`
- `POST /api/v1/integrations/discover`
- `GET /api/v1/integrations/{id}`
- `POST /api/v1/integrations/{id}/connect`
- `POST /api/v1/integrations/{id}/health-check`
- `POST /api/v1/integrations/{id}/start`
- `POST /api/v1/integrations/{id}/stop`
- `POST /api/v1/integrations/{id}/install` (approval required)
- `GET /api/v1/integrations/{id}/logs`
- `GET /api/v1/runtimes/{id}/models`
- `PUT /api/v1/applications/{id}/model-assignment`
- `GET /api/v1/tool-servers/{id}/tools`
- `PUT /api/v1/applications/{id}/tool-assignments`
- `GET /api/v1/operations/{operation_id}`

Mutations should be idempotent where possible and return operation IDs. The operation record, not the UI click, is authoritative.

## 13. Delivery milestones

- **M0 — contract:** this document and initial catalogue.
- **M1 — registry core:** schemas, persistence, adapter loader, operation journal, state machine and mock adapter tests.
- **M2 — read-only discovery:** installed applications/runtimes and local endpoints; no install/start actions.
- **M3 — first adapters:** local model runtime, then Hermes and OpenCode based on verified interfaces.
- **M4 — dashboard:** overview, integration cards/details, capability-driven actions, logs and state.
- **M5 — security:** approvals, secret broker, permission enforcement and sandbox.
- **M6 — benchmark:** safe Code_zamery adapter and evidence-backed results.
- **M7 — tools and teams:** MCP catalogue, assignments and repository workflows.

## 14. Acceptance criteria

- New adapters can be added without changing dashboard core.
- Unknown/unsupported capabilities are explicit.
- Discovery is read-only.
- Start/stop applies only to registry-managed process identities.
- Health is protocol/capability-based and timestamped.
- Model/tool assignments are scoped and verified.
- Remote access and code execution are disabled unless approved and enforceable.
- Every mutation has an operation record and evidence; failures are visible.
