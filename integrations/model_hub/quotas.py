"""UAT Model Hub — quota control (fail-closed, no fabricated percentages/reset).

Quota states: AVAILABLE / EXHAUSTED / UNKNOWN. UNKNOWN is never treated as
unlimited. A quota observation carries a source and a checked-at timestamp.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

QUOTA_AVAILABLE = "AVAILABLE"
QUOTA_EXHAUSTED = "EXHAUSTED"
QUOTA_UNKNOWN = "UNKNOWN"
QUOTA_STATES = frozenset({QUOTA_AVAILABLE, QUOTA_EXHAUSTED, QUOTA_UNKNOWN})


class QuotaError(ValueError):
    """Raised when a quota decision blocks a request."""


@dataclass(frozen=True)
class QuotaRecord:
    state: str
    source: str
    checked_at: float
    is_fresh: bool = True

    def __post_init__(self) -> None:
        if self.state not in QUOTA_STATES:
            raise QuotaError(f"invalid quota state: {self.state!r}")
        if not isinstance(self.source, str) or not self.source.strip():
            raise QuotaError("quota source is required")


def evaluate_quota(record: QuotaRecord | None, *, max_age_seconds: float | None = None,
                   now: Callable[[], float] = time.time) -> str:
    """Return the effective quota state. UNKNOWN is not AVAILABLE.

    A missing record, a stale record, and an UNKNOWN record all produce a
    blocking state (NOT AVAILABLE and NOT unlimited).
    """
    if record is None:
        return QUOTA_UNKNOWN
    if not record.is_fresh:
        return QUOTA_UNKNOWN
    if max_age_seconds is not None:
        if now() - record.checked_at > max_age_seconds:
            return QUOTA_UNKNOWN
    return record.state


def quota_blocks(state: str) -> bool:
    """True when a quota state forbids execution (EXHAUSTED or UNKNOWN)."""
    return state != QUOTA_AVAILABLE


def quota_reason(state: str) -> str:
    return "quota_exhausted" if state == QUOTA_EXHAUSTED else "quota_unknown"