# UAT Dependency Graph
**Document ID:** UAT-DOC-014  
**Status:** INITIAL GRAPH — verify against current code  
**Last updated:** 2026-12-18

## Core dependency model
```text
Knowledge Core
  ├── Task Ledger
  ├── ADR Register
  ├── Audit Registry
  └── Agent Handoff
        |
Task Coordinator / future Orchestrator
        |
OpenCode / approved clients
        |
Model Hub / Gateway
        |
Hub Router
        |
Provider Policy (admission)
        |
Dispatcher (single execution path)
        |
Provider adapters
  ├── OpenCode
  ├── AnyModel
  └── Beget

Sleepytoken CLI -> UAT bridge/adapter -> Dispatcher
Hydra (optional, research-gated) -> coordination layer; no provider bypass
Dashboard -> reads governed state and exposes authorized management actions
```

## Dependency rules
- Knowledge Core documents describe and govern the system; they are not a parallel runtime router.
- Task coordination depends on the ledger and handoff protocol.
- Audit scope follows changed components and their direct/critical dependencies.
- Provider adapters depend on Provider Policy and Dispatcher contracts.
- Sleepytoken depends on a working bridge and adapter; it must not call provider APIs directly.
- Dashboard depends on real state sources; it must not invent availability, pricing, or health.
- Hydra is optional and blocked until product identity, official source, licence, and architecture are verified.

## Initial workstream dependencies
| Workstream | Depends on | Can proceed independently |
|---|---|---|
| TASK-009 Knowledge Core | Existing docs inventory | Document drafting and validation |
| TASK-007 Catalog reconciliation | Seed roster, bootstrap, registry | Offline tests and source review |
| TASK-008 OpenCode connection | Hub runtime, secure token, OpenCode config | Prepare additive diff and rollback |
| Sleepytoken bridge | Adapter contract, CLI argument contract, Dispatcher | Offline bridge design/tests |
| Command Center | Existing dashboard, authoritative spec, data contracts | Inventory current modules |
| Hydra research | Exact product identity, official sources | Research only; no installation |

## Change impact procedure
1. Identify changed files/components.
2. Map them to this graph.
3. Select directly dependent tests and interfaces.
4. Include cross-cutting safety/auth/cost tests when relevant.
5. Record excluded scopes and why they are unaffected.
6. Update this graph only when architecture/dependencies change, not after every code edit.
