"""Fail-closed execution policy for the hybrid audit control plane.

This module does not call providers or OpenCode. Integrators must call
assert_execution_allowed() for the parent AND every child task immediately
before dispatch. The allowlist is intentionally empty unless supplied by a
trusted, current configuration after owner review.
"""
from dataclasses import dataclass


class PolicyDenied(PermissionError):
    """Raised when an execution request is outside the approved policy."""


@dataclass(frozen=True)
class ExecutionRequest:
    model_id: str
    task_approved: bool
    paid_inference_approved: bool = False
    automatic_paid_fallback: bool = False
    pricing_status: str = "unknown"
    pricing_evidence: str | None = None
    is_child_task: bool = False


@dataclass(frozen=True)
class ExecutionPolicy:
    allowed_free_models: frozenset[str] = frozenset()
    allow_paid_inference: bool = False
    allow_automatic_paid_fallback: bool = False


def assert_execution_allowed(
    request: ExecutionRequest, policy: ExecutionPolicy
) -> None:
    """Raise PolicyDenied unless every condition is explicitly satisfied."""
    if not request.task_approved:
        raise PolicyDenied("task is not explicitly owner-approved")

    if request.automatic_paid_fallback or policy.allow_automatic_paid_fallback:
        raise PolicyDenied("automatic paid fallback is disabled")

    if request.model_id not in policy.allowed_free_models:
        raise PolicyDenied("model is not in the explicit free-model allowlist")

    if request.pricing_status != "verified_free":
        raise PolicyDenied("model pricing is not verified as free")

    if not request.pricing_evidence or not request.pricing_evidence.strip():
        raise PolicyDenied("missing current pricing evidence")

    # Paid execution remains disabled unless both policy and request authorize it.
    # This first baseline intentionally rejects paid models even if flags are set:
    # paid execution requires a separately reviewed implementation and approval.
    if request.paid_inference_approved or policy.allow_paid_inference:
        raise PolicyDenied("paid inference is not implemented in this phase")

    # Child tasks are checked independently; this field is retained for audit
    # logging by adapters and does not inherit parent authorization.
    return
