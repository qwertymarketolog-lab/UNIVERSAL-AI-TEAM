"""UAT Model Hub — health checks (availability of providers/models).

Pure decision logic over caller-supplied availability snapshots. No network
I/O is performed here; a provider availability probe is injected.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .catalog import AVAILABILITY_ACTIVE, AVAILABILITY_INACTIVE, AVAILABILITY_UNKNOWN


class HealthError(ValueError):
    """Raised when a health check is requested with invalid inputs."""


@dataclass(frozen=True)
class HealthSnapshot:
    """Availability snapshot for a provider or model with freshness control."""

    model_id: str
    available: bool
    checked_at: float


def evaluate_availability(
    snapshot: HealthSnapshot | None,
    *,
    now: Callable[[], float] = time.time,
    max_age_seconds: float | None = 900.0,
) -> str:
    """Return availability status; unknown/stale is UNKNOWN (never ACTIVE)."""
    if snapshot is None:
        return AVAILABILITY_UNKNOWN
    if max_age_seconds is not None and now() - snapshot.checked_at > max_age_seconds:
        return AVAILABILITY_UNKNOWN
    return AVAILABILITY_ACTIVE if snapshot.available else AVAILABILITY_INACTIVE


def is_available(status: str) -> bool:
    return status == AVAILABILITY_ACTIVE