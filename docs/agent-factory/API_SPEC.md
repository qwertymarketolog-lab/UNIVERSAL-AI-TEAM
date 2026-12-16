# API Specification

> Status: Proposed interface contract — not implemented; endpoint paths and schemas are subject to Stage 0 validation.

## 1. API principles

- Version all externally consumed contracts.
- Authenticate users, services and workers.
- Authorize every action through Policy Engine.
- Use idempotency keys for task creation and mutating requests.
- Return stable error codes and correlation IDs.
- Never expose secrets in responses.
- Treat webhook delivery as at-least-once and make consumers idempotent.

## 2. Proposed resources

| Method | Resource | Purpose |
|---|---|---|
| POST | `/api/v1/tasks` | Create task |
| GET | `/api/v1/tasks/{task_id}` | Read task state |
| POST | `/api/v1/tasks/{task_id}/plan` | Submit or revise plan |
| POST | `/api/v1/tasks/{task_id}/approvals` | Record an approval decision |
| POST | `/api/v1/tasks/{task_id}/cancel` | Request cancellation |
| GET | `/api/v1/tasks/{task_id}/events` | Read event timeline |
| GET | `/api/v1/tasks/{task_id}/evidence` | List evidence |
| GET | `/api/v1/tasks/{task_id}/artifacts` | List candidate artifacts |
| POST | `/api/v1/tasks/{task_id}/acceptance` | Record owner acceptance |
| GET | `/api/v1/models` | List currently eligible model options |
| GET | `/api/v1/health` | Service health |

These are logical resource proposals, not a claim that routes exist.

## 3. Task creation request

Required fields: project ID, objective, scope or target module, acceptance criteria, requester and idempotency key. Optional fields: non-goals, priority, deadline and requested risk class. Server derives policy, repository identity and required approvals; clients cannot self-assign privileged capabilities.

## 4. Approval request

An approval request includes operation, canonical target, argument digest, requested scope, maximum amount/currency when relevant, usage mode, expiry and reason. Approval response records approver identity and immutable approval ID. Changing target or arguments invalidates the approval.

## 5. Error model

Stable categories: INVALID_REQUEST, NOT_FOUND, UNAUTHENTICATED, FORBIDDEN, APPROVAL_REQUIRED, POLICY_DENIED, CONFLICT, IDEMPOTENCY_CONFLICT, QUOTA_EXCEEDED, PROVIDER_UNAVAILABLE, VERIFICATION_FAILED, UNKNOWN_STATE and INTERNAL_ERROR.

## 6. Events and webhooks

Events carry event ID, schema version, task/run/job correlation IDs, sequence, timestamp, actor, type and payload reference. Webhooks are signed, retried with bounded backoff and deduplicated by event ID. Do not put secret values or full sensitive prompts in event payloads.

## 7. Authentication and authorization

Use existing UAT identity/control-plane mechanisms only after their current implementation is verified. Service-to-service credentials must be scoped, rotated and kept outside source control. Authorization is evaluated server-side for every request.

## 8. Compatibility

Maintain schema versions and explicit migration/deprecation windows. API consumers must reject unknown critical fields/states safely. Contract tests are required before implementation is accepted.
