# UAT Agent Factory

> Status: Proposed architecture — documentation only; no implementation is implied.

UAT Agent Factory is the governed, model-agnostic engineering automation platform for UNIVERSAL-AI-TEAM. It accepts scoped engineering tasks, assembles project context, plans work, dispatches specialized agents, verifies changes independently, preserves evidence, and escalates decisions that require the owner.

## Design principles

1. **Owner authority:** strategy, scope exceptions, spend, sensitive access and releases remain under explicit owner control.
2. **Evidence over claims:** agent assertions are not proof; missing evidence is UNKNOWN, not PASS.
3. **Independent verification:** a Coder cannot approve its own work.
4. **Least privilege:** every task has explicit paths, tools, budget and operation limits.
5. **Replaceable runtimes:** OpenCode and other executors are adapters, not the platform core.
6. **Recoverability:** task state, artifacts, decisions and handoffs survive process or model failure.
7. **No silent mutation:** commits, pushes, merges, deployments, destructive actions and policy changes require the applicable approval.
8. **Incremental autonomy:** autonomy expands only after measurable reliability and explicit policy approval.

## Documents

- [Master architecture](MASTER_ARCHITECTURE.md)
- [Agent roles and contracts](AGENT_ROLES_AND_CONTRACTS.md)
- [Orchestration and lifecycle](ORCHESTRATION_AND_LIFECYCLE.md)
- [Context Engine](CONTEXT_ENGINE_SPEC.md)
- [Model Router](MODEL_ROUTER_SPEC.md)
- [Workspace Manager](WORKSPACE_MANAGER_SPEC.md)
- [Tool Gateway and Policy Engine](TOOL_GATEWAY_AND_POLICY.md)
- [Verification and Evidence](VERIFICATION_AND_EVIDENCE.md)
- [Security and Budget](SECURITY_AND_BUDGET.md)
- [Data Model](DATA_MODEL.md)
- [API specification](API_SPEC.md)
- [Implementation roadmap](IMPLEMENTATION_ROADMAP.md)
- [Architecture decisions](DECISIONS.md)

## Relationship to existing UAT components

- **UAT Core:** reuse existing task, project and control-plane capabilities where verified; do not assume undocumented interfaces.
- **OpenCode:** initial coding executor through an adapter.
- **OpenHands:** candidate alternative executor, subject to a bounded evaluation.
- **GPT Arena:** future source of model-quality and cost evidence; router must still verify live provider/model availability and current prices.
- **Telegram:** owner-facing command, approval and notification interface; not an unrestricted shell.
- **Computer-use runtimes:** optional isolated executor class, never a trusted policy authority.

## Current status

This directory records a target architecture and proposed decisions. It does not assert that the orchestrator, adapters, policy engine, verification pipeline, dashboard or autonomous loops are implemented or running. Stage 0 must reconcile this proposal with the current repository and accepted governance before implementation.
