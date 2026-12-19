# ADR-0011: Independent Universal AI LAB Dashboard and Integration Registry

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owner:** Repository owner
- **Related:** `PRODUCT_VISION.md`, `architecture/SYSTEM_ARCHITECTURE.md`, `integrations/UNIVERSAL_AI_LAB_REGISTRY_ADAPTER_CONTRACT.md`

## Context

The platform must provide one simple dashboard for local AI work while allowing different AI applications, model providers, runtimes, tool servers, benchmarks and project connectors to coexist. Hermes, OpenCode and other programs are useful integrations, but none should become a mandatory platform core. Users should not need to operate each program through a separate interface for routine platform management.

## Decision

1. Build an independent dashboard/control plane named **UNIVERSAL AI LAB**.
2. Support three dashboard presets: **Unified AI LAB**, **Benchmark + Agent Lab**, and **AI Development Team**. They are views over one shared system, not separate products.
3. Use local-first operation. Remote/cloud APIs are optional, explicitly identified and disabled unless configured/approved.
4. Connect applications, model runtimes/providers, models, tool servers, benchmarks and project sources through versioned adapters and a central registry.
5. Keep applications, models and tools as distinct resource types with scoped assignments.
6. Drive dashboard controls from adapter-declared capabilities. Unsupported operations must remain visibly unsupported.
7. Enforce default-deny permissions, approval for consequential mutations, auditable operations and isolated code execution.
8. Preserve existing projects and source archives; integrate through separate modules/adapters rather than copying or rewriting their source.

## Consequences

- The dashboard and registry can remain available when any one agent application is unavailable.
- New compatible applications/providers/tools can be added without redesigning the dashboard.
- Adapter development and compatibility verification become explicit work items.
- Initial implementation is staged: registry core, read-only discovery, adapters, dashboard, security/sandbox, benchmark integration, then teams.
- This ADR records an accepted direction; it does not claim that the dashboard or adapters are implemented or deployed.
