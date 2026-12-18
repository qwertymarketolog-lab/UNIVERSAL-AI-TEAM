# UAT Project Context
**Document ID:** UAT-DOC-006  
**Status:** RECONSTRUCTED CONTEXT — verify against local repository before treating as current  
**Last updated:** 2026-12-18

## 1. Project identity
Project: Universal AI Team (UAT)  
Primary local repository reported by owner/agents: `~/UNIVERSAL-AI-TEAM-INTEGRATION`  
Related central governance repository reported in prior project context: `qwertymarketolog-lab/UNIVERSAL-AI-TEAM`  
Reported working branch: `integration/uat-unified-20261217`  
Reported HEAD at prior audit: `eb0e02e201c334b0024f69cd5b08e04c989c0f3e`

These repository facts are historical reports, not a fresh inspection. Verify before relying on them.

## 2. Project objective
Build a unified, governed AI team with OpenCode as a primary interaction surface; UAT Model Hub as the unified catalog and gateway; one Dispatcher and Provider Policy; provider routes for OpenCode, AnyModel, and Beget; a Command Center; and Sleepytoken integration through the UAT adapter. Hydra is a possible coordination extension, pending exact product identification and research.

## 3. Important existing components (reported)
- `integrations/opencode/dispatcher.py` — intended single execution path.
- `integrations/opencode/provider_policy.py` — provider/model admission gate.
- `integrations/opencode/model_selection.py` — role and level model selection.
- `integrations/opencode/team_switch.py` — team profile switching metadata.
- `integrations/opencode/sleepytoken_adapter.py` — Sleepytoken-to-Dispatcher adapter.
- `integrations/model_hub/` — catalog, pricing, quotas, providers, health, registry, router, gateway, server, bootstrap, AnyModel sync.
- `integrations/dashboard/management_server.py` — management dashboard service, reported port 8788.
- `registry/catalog-seed.json` — reported canonical seed roster of 46 records.

## 4. Team profiles and invariants
- `UAT-FREE-5`: levels L1–L5.
- `UAT-BEGET-6`: levels L1–L6.
- Auditor fixed to `opencode/nemotron-3.5-lightning-free`.
- Existing role/model mappings must be preserved unless an owner-approved ADR changes them.
- Hydra must not become a second Dispatcher or Router.
- Sleepytoken must not bypass the UAT Adapter and Dispatcher.

## 5. Provider facts and caveats
### OpenCode
Reported roster: 11 free catalog entries. Catalog membership does not prove availability or inference.

### Beget
Reported roster: 32 chat models and upstream `https://api-llm.beget.com/v1`. Pricing/quota evidence was not confirmed in the supplied report. Paid execution remains gated.

### AnyModel
Reported roster: 3 model IDs. Prior API access returned Cloudflare Error 1010, categorized as `browser_signature_banned`, `owner_action_required`, `retryable:false`. This is not proof that the API key is invalid. Do not bypass the WAF.

## 6. Historical runtime discrepancy
Latest supplied Architect report:
- declared seed roster: 46 (11 OpenCode + 32 Beget + 3 AnyModel);
- running Hub: 8;
- OpenCode models visible through Gateway: 0;
- verified live inference: 0.

These numbers describe different layers. Do not combine them or present the 46 declared records as 46 working models.

## 7. Current knowledge gaps
- Fresh local Git status and exact docs tree.
- Current running Hub process and startup environment.
- Secure shared token availability for Hub and OpenCode.
- Live OpenCode Gateway discovery.
- Provider pricing, quota, health, and inference verification.
- Hydra product identity and official licence/source.
- Authoritative Command Center specification.
- Sleepytoken bridge/CLI live integration.

## 8. Context maintenance
Update this file when project identity, repository layout, core components, or critical invariants change. Put dated operational facts in `SYSTEM-STATE.md`, durable decisions in the ADR, and unresolved defects in `KNOWN-ISSUES.md`.
