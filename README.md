# UNIVERSAL-AI-TEAM

**Universal AI development team, project intelligence and infrastructure management.**

Центральный управляющий репозиторий для знаний, правил, реестров и координации ИИ-команды по всем проектам и инфраструктуре владельца.

## Mandatory entry point for AI

**Every agent must start with [AI_MANIFEST.md](AI_MANIFEST.md) and [AGENTS.md](AGENTS.md).** The manifest defines authority, permissions, evidence standards, task lifecycle, model routing and completion requirements.

## Structure

| Path | Purpose |
|---|---|
| [AI_MANIFEST.md](AI_MANIFEST.md) | Main AI constitution and startup protocol |
| [PRODUCT_VISION.md](PRODUCT_VISION.md) | What the universal system is being built to do |
| [prompts/UNIVERSAL_AGENT_INSTRUCTIONS.md](prompts/UNIVERSAL_AGENT_INSTRUCTIONS.md) | Common instructions for every connected AI bot |
| [architecture/SYSTEM_ARCHITECTURE.md](architecture/SYSTEM_ARCHITECTURE.md) | System layers, data flow and security boundaries |\n| [architecture/ANYMODEL_BEGET_COMPARISON.md](architecture/ANYMODEL_BEGET_COMPARISON.md) | Preliminary AnyModel vs Beget provider comparison |\n| [architecture/AI_PROVIDER_INTEGRATION_PLAN.md](architecture/AI_PROVIDER_INTEGRATION_PLAN.md) | Additive provider integration plan preserving existing routes |\n| [architecture/PROVIDER_ROUTING_POLICY.md](architecture/PROVIDER_ROUTING_POLICY.md) | Capability-based routing, budget and fallback policy |\n| [tasks/PROVIDER_BENCHMARK.md](tasks/PROVIDER_BENCHMARK.md) | Reproducible AnyModel vs Beget benchmark protocol |
| [integrations/](integrations/) | Onboarding contract and profiles for each AI runtime |
| [integrations/opencode/](integrations/opencode/) | OpenCode 1.19.6 source findings, safe config examples and primary/subagent test protocol |
| [registry/INTEGRATIONS.md](registry/INTEGRATIONS.md) | Status of connected runtimes and bots |
| [AGENTS.md](AGENTS.md) | Mandatory repository-level agent instructions |
| governance/ | Policies, permissions and evidence standards |
| registry/ | Project, model and infrastructure registries |
| team/ | Agent roles and handoff protocol |
| operations/ | Telegram, control-plane architecture and runbooks |
| decisions/ | Accepted and proposed architecture decisions |
| tasks/ | Roadmap, task register and task template |

## Core operating principles

1. This repository governs work; it is not a copy of project source code.
2. Existing projects are not modified without a separately approved task and scope.
3. No secrets, credentials, tokens, private keys, cookies or sensitive personal data in Git.
4. Prefer free/low-cost models for audits; use paid models for approved engineering where justified by current verified registry and budget.
5. Risky actions require explicit owner approval for the exact target and operation.
6. Every material fact has a source, timestamp and verification status.
7. Unknown, inconclusive or conflicting evidence means HOLD for consequential actions.
8. Completion requires reproducible checks and independently assessed evidence.

## Current maturity

The repository now contains the AI manifest, mandatory agent instructions, governance and evidence standards, project/model/host snapshots, team protocol, control-plane target architecture, and implementation roadmap.

**Important:** Documentation and target architecture do not mean the local orchestrator, Telegram control plane or automatic synchronization are already deployed. See [tasks/ROADMAP.md](tasks/ROADMAP.md) for remaining work.

## Key documents

- [Operating policy](governance/OPERATING_POLICY.md)
- [Evidence standard](governance/EVIDENCE_STANDARD.md)
- [Project registry](registry/PROJECTS.md)
- [Models and providers](registry/MODELS_AND_PROVIDERS.md)
- [Agent protocol](team/AGENT_PROTOCOL.md)
- [Control plane](operations/CONTROL_PLANE.md)
- [Roadmap](tasks/ROADMAP.md)
- [Task template](tasks/TASK_TEMPLATE.md)
