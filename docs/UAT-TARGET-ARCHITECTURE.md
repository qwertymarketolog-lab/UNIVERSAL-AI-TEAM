# UAT — Target Architecture
**Document ID:** UAT-DOC-002  
**Status:** MIXED — existing architecture facts and proposed target extensions  
**Last updated:** 2026-12-18

## 1. Architectural principles
- One authoritative Model Hub for model catalog and gateway functions.
- One Dispatcher for task execution.
- One Provider Policy/admission gate for execution eligibility.
- One authoritative project knowledge store, with version-controlled documents as the durable baseline.
- Orchestration coordinates work; it does not silently create a second execution path.
- Provider catalog, provider availability, pricing, quota, runtime health, and verified inference are separate dimensions.
- Fail closed when price, quota, authorization, or availability is unknown.

## 2. Current architecture — reported project baseline
The following is reconstructed from project conversation reports and is not a fresh local inspection:
- OpenCode is intended as the primary UI/CLI entry point.
- `integrations/model_hub/` contains catalog, pricing, quotas, providers, health, registry, router, gateway, server, bootstrap, and AnyModel synchronization components.
- `integrations/opencode/dispatcher.py` is the intended single execution path.
- `integrations/opencode/provider_policy.py` provides admission policy.
- `integrations/opencode/model_selection.py` and `team_switch.py` provide role/team selection and profile switching.
- `integrations/opencode/sleepytoken_adapter.py` adapts Sleepytoken tasks to the Dispatcher.
- Dashboard management service was reported on loopback port 8788; a legacy dashboard server was reported to default to 8787, which conflicts with the Model Hub.
- Catalog seed was reported as 46 declared records: 11 OpenCode, 32 Beget, 3 AnyModel. At the latest supplied runtime report, the live Hub still returned 8 records. These are different states and must not be conflated.
- AnyModel synchronization was blocked by Cloudflare Error 1010 (`browser_signature_banned`); no WAF bypass is permitted.
- Beget pricing/quota and live inference were not established by the supplied evidence.
- Hydra integration was not present in the inspected local repository according to the supplied Architect report.

## 3. Target logical view
```text
Human Owner
    |
UAT Command Center / Governance
    |
UAT Knowledge Core <----> Task & Decision Ledger
    |
UAT Orchestrator (coordination only)
    |
OpenCode / approved clients
    |
UAT Model Hub / Gateway
    |
Hub Router -> Provider Policy -> Dispatcher
    |
Provider adapters: OpenCode | AnyModel | Beget | future providers
```

Sleepytoken must enter through its UAT adapter and the same Dispatcher. Hydra, if approved after research, is a coordination capability above the existing execution path, not a replacement Dispatcher or an ungoverned provider bypass.

## 4. Execution invariants
1. Every execution request passes through the approved Dispatcher.
2. Every provider/model candidate passes the same admission policy.
3. Unknown price, quota, authorization, or availability means HOLD/DENY, not free/available.
4. No automatic paid fallback.
5. Paid inference requires explicit owner authorization for the applicable scope.
6. Auditor remains `opencode/nemotron-3.5-lightning-free` unless the owner approves a documented change.
7. FREE-5 and BEGET-6 profiles and role mappings are preserved unless changed through an ADR.
8. Model IDs containing `free` are not proof of zero price.
9. Catalog membership is not proof of runtime availability or verified inference.

## 5. Knowledge Core
The Knowledge Core is a governance/documentation layer, not a new runtime database by default. Its first implementation is version-controlled Markdown with:
- master vision and target architecture;
- agent operating rules;
- safety and trust policy;
- project context and live state;
- known issues;
- architecture decision records;
- roadmap and change/dependency log.

A structured database or automated context API is a future proposal and requires an ADR after the Markdown baseline proves useful.

## 6. Open questions
- Confirm actual local repository paths and existing document equivalents.
- Confirm live Hub process/bootstrap and secure token provisioning.
- Confirm dynamic catalog behavior in the installed OpenCode version.
- Confirm Beget pricing/quota evidence and AnyModel owner-side resolution.
- Identify the exact Hydra product meant by the project and verify official source/licence before integration.
- Obtain the authoritative Command Center specification and reconcile it with the implementation.

## 7. Architecture change rule
Any proposal that adds a second source of truth, router, dispatcher, queue, or provider execution path requires an ADR describing why existing components cannot satisfy the requirement, migration, rollback, and operational cost.
