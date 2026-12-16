# Tool Gateway and Policy Engine

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Purpose

Every consequential capability is mediated by Tool Gateway and authorized by Policy Engine. Agent prompts are not a security boundary.

## 2. Gateway responsibilities

- authenticate task, agent, runtime and workspace identity;
- expose a small allowlisted tool surface;
- validate arguments against schemas;
- enforce path, command, network and resource constraints;
- attach task/run/job and approval references to each action;
- record request, decision, execution result and artifact references;
- support cancellation, timeouts, rate limits and idempotency;
- redact secrets from logs and outputs;
- return structured policy denials and execution errors.

## 3. Capability classes

READ_REPOSITORY, SEARCH_CONTEXT, WRITE_SCOPED_FILES, RUN_TESTS, RUN_BUILD, INSTALL_DEPENDENCY, NETWORK_READ, GIT_BRANCH, GIT_COMMIT, GIT_PUSH, CREATE_PR, MERGE, DEPLOY, DELETE_RESOURCE, CHANGE_POLICY, SPEND.

Each task receives only the minimum required capabilities. Capabilities are short-lived and scoped to exact resources.

## 4. Policy decision

A decision includes allow/deny/require-approval, policy version, principal, task, action, resource, arguments digest, applicable limits, reason, timestamp and expiry. Denials are final for that request; agents cannot retry with altered parameters to evade the denial.

## 5. Approval binding

An approval must bind:
- unique approval ID;
- approving owner identity;
- exact operation and canonical target;
- repository/project and ref where relevant;
- argument/payload digest;
- allowed scope and maximum amount if spending;
- expiry and single/multi-use semantics;
- revocation state.

Any material change to target, arguments, scope or payload invalidates the approval. Approval is not a general permission grant.

## 6. Command execution

Prefer typed tools over arbitrary shell. Where shell is necessary, use constrained working directory, environment, command policy, time/resource limits and output redaction. No ambient credentials by default. Network egress is deny-by-default or restricted to explicit destinations.

## 7. Computer-use tools

Treat GUI/computer-use as a high-risk executor. Run in isolated sessions with visible action logs, domain restrictions and per-action policy checks. Never allow the computer-use agent to approve its own actions or bypass the Gateway.

## 8. Policy hierarchy

Owner instruction for the exact task, accepted repository governance, project policy, task policy and runtime constraints are reconciled. More restrictive applicable policy wins. Conflicts produce HOLD. No agent or learning process may weaken higher-level policy.

## 9. Acceptance criteria

Prove that out-of-scope writes, unapproved network calls, unauthorized Git actions and expired/mismatched approvals are denied and auditable.
