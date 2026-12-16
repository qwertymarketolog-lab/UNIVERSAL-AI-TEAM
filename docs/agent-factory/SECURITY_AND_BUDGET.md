# Security and Budget

> Status: Proposed architecture — documentation only; no implementation is implied.

## 1. Threat model

Protect source code, credentials, owner data, provider accounts, production systems, hidden evaluation assets, task integrity and audit evidence from malicious prompts, compromised dependencies, buggy agents, accidental writes, credential leakage and runaway spending.

## 2. Core controls

- least privilege and short-lived scoped capabilities;
- isolated workspaces and worker processes;
- deny-by-default network and host access;
- secret redaction and no credentials in model context unless specifically approved and technically necessary;
- untrusted-input labeling and prompt-injection defenses;
- dependency and artifact provenance;
- immutable action/evidence journal;
- per-task and aggregate budgets;
- approval binding and expiry;
- independent security review for high-risk changes;
- recovery and incident stop controls.

## 3. Data classification

At minimum: PUBLIC, INTERNAL, CONFIDENTIAL, SECRET. Secret values are never sent to model providers or stored in Git/logs. Provider transmission of source/task content must be explicitly classified and governed by provider policy, task authorization and data minimization.

Hidden tests, reference answers, private rubrics, canary/poison data and other protected evaluation assets must remain outside ordinary agent/provider context. If a task input must be transmitted to an external provider, transmit only the minimum authorized content; do not include protected evaluation assets.

## 4. Budget hierarchy

Enforce all applicable limits simultaneously:
- provider/account;
- tenant;
- project;
- task;
- run/job;
- individual call.

The effective available amount is the minimum remaining applicable limit. Approval does not override a stricter budget limit. Currency must be explicit and consistent; do not silently convert currencies. Pricing must have source and timestamp.

## 5. Reservations and reconciliation

Before a paid operation, reserve estimated maximum exposure where supported. Record approval ID, currency, maximum amount, usage mode, run/task scope, provider quote/pricing version and expiry. After execution reconcile actual provider usage, retries, failed calls, fees and adjustments. Release unused reservation. Stop when remaining budget is exhausted or usage cannot be reliably measured under policy.

## 6. Approval semantics

SINGLE_USE authorizes one exact operation. MULTI_USE authorizes repeated operations only within the approved run/task scope, exact target and aggregate max amount. Any increase in scope or cap requires a new approval. Approval never grants unrelated tool permissions.

## 7. Abuse and anomaly controls

Detect prompt injection, unusual tool sequences, repeated failures, unexpected network destinations, abnormal token/cost growth, secret-like output and attempts to alter policy. Pause affected execution and preserve evidence. Do not automatically retry suspicious actions.

## 8. Incident response

Provide kill switch for new dispatch and tool calls, revoke active capabilities, isolate affected workspace, preserve logs/artifacts and notify owner. Recovery requires reconciliation of partial writes and credential exposure assessment. Do not delete evidence during containment.

## 9. Acceptance criteria

Security design is not operational until controls are implemented and tested. Tests must demonstrate scope enforcement, secret redaction, approval binding, budget stop, network restrictions and recovery behavior.
