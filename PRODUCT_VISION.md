# UNIVERSAL-AI-TEAM — Product Vision

## 1. What we are building

Build a persistent, multi-agent AI operating system for the owner's projects and development environment.

The system should let the owner describe a goal once, from a convenient interface, and have a coordinated team:
- understand the goal and relevant project history;
- inspect the correct repositories, branches, files and runtime state;
- create a plan and identify risks;
- assign bounded work to specialist agents;
- execute approved tasks using available tools;
- test and independently verify results;
- preserve decisions, evidence and project knowledge;
- report progress and ask only for decisions that genuinely require the owner.

The system is intended to reduce repeated explanations and manual coordination. It must not hide important decisions or pretend that unavailable capabilities exist.

## 2. Product principles

1. **One shared brain:** central knowledge and rules live in UNIVERSAL-AI-TEAM.
2. **Many interchangeable workers:** models and bots can change without losing project knowledge.
3. **One accountable coordinator:** every task has one lead responsible for synthesis and closure.
4. **Project isolation:** agents see only the project/context needed for their assignment.
5. **Permission before action:** read-only by default; risky writes require explicit approval.
6. **Evidence before claims:** every completion is backed by reproducible evidence.
7. **Memory is maintained:** decisions, project facts, runbooks and task outcomes are written back to the central repository.
8. **No unnecessary owner workload:** automate routine discovery, status collection, documentation and safe verification; ask the owner only for choices, approvals or missing facts that cannot be established safely.
9. **Model independence:** use the best available model for a role, but do not bind governance to a vendor.
10. **Fail closed:** missing access, stale information, policy conflict or uncertain state means HOLD.

## 3. Owner experience

The owner should be able to:
- send a goal in Telegram or another approved interface;
- see a concise plan, risks, assigned agents and expected cost;
- approve or reject actions that need permission;
- receive progress updates only at meaningful milestones or blockers;
- inspect final evidence, changed files, commits, tests and limitations;
- ask the team to continue work without repeating established context.

The owner remains the final decision-maker for product direction, legal/commercial commitments, spending, deployment and destructive operations.

## 4. System capabilities

### Knowledge and memory
- Central project registry and project-specific context.
- Model/provider/agent registry with verified status and cost data.
- Accepted decisions (ADRs), task history, runbooks and evidence index.
- Source and freshness metadata for operational facts.
- Controlled import of knowledge from chats and external systems; no automatic trust in unverified claims.

### Planning and coordination
- Request intake and task decomposition.
- Dependency graph and bounded parallel assignments.
- Role/model selection based on capability, reliability, cost and access.
- Conflict detection and escalation.
- Shared task state and owner approvals.

### Execution
- Repository inspection and code changes in approved workspaces.
- Build, test, review and documentation workflows.
- Local infrastructure diagnostics and approved maintenance.
- Browser/API integrations through explicit connectors.
- Isolated execution, logs, timeouts, cancellation and rollback where feasible.

### Verification
- Independent QA and security review.
- Reproducible test records and raw artifacts.
- Evidence-backed status: VERIFIED, INFERRED, UNVERIFIED, UNKNOWN, INCONCLUSIVE or HOLD.
- No automatic DONE based only on an agent's self-report.

### Interfaces
- Telegram as a conversational control surface.
- OpenCode as one local execution/model runtime.
- Additional bots and AI services connected through the same integration contract.
- GitHub as the governance and collaboration record.

## 5. What the system is not

- Not one giant prompt that grants every bot unrestricted access.
- Not an unrestricted root shell exposed through Telegram.
- Not a guarantee that every model can use every tool.
- Not an automatic deployment or payment system.
- Not a replacement for owner approval or legal accountability.
- Not a claim that planned adapters or services are already operational.

## 6. Success criteria

The system is successful when:
- a newly connected agent can discover and load the correct rules and project context;
- a task can be submitted once and tracked across agents and interfaces;
- agents do not need the owner to repeat known project facts;
- each agent operates within an enforceable permission boundary;
- changes are tested and independently reviewed;
- the central knowledge base is updated from verified outcomes;
- the owner can understand current work, blockers, cost and risk from one status view;
- a failed model, bot or interface can be replaced without losing task state or project memory.

## 7. Delivery strategy

Build in layers:
1. Governance and universal agent contract.
2. Knowledge schema and project context packages.
3. OpenCode integration and proof that fresh sessions load the contract.
4. Shared task/approval/evidence service.
5. Telegram read-only interface.
6. Approved execution capabilities.
7. Additional bots, providers and automated knowledge refresh.

Do not build a complex orchestration platform before proving the smallest end-to-end workflow.