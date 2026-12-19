"""Validated, dependency-free registry and operation data models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

INSTALL_STATES = frozenset({"not_found", "not_installed", "installing", "installed", "update_available", "uninstalling", "failed", "unknown"})
CONNECTION_STATES = frozenset({"disconnected", "connecting", "connected", "degraded", "failed", "unknown"})
RUNTIME_STATES = frozenset({"stopped", "starting", "running", "stopping", "crashed", "unknown"})
HEALTH_STATES = frozenset({"healthy", "degraded", "unhealthy", "unknown"})
ORIGINS = frozenset({"local", "remote", "bundled", "project"})
OPERATION_STATUSES = frozenset({"success", "partial", "error", "unsupported", "needs_approval"})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class IntegrationRecord:
    id: str
    type: str
    display_name: str
    adapter_id: str
    adapter_version: str
    integration_version: str | None = None
    install_state: str = "unknown"
    connection_state: str = "unknown"
    runtime_state: str = "unknown"
    health_state: str = "unknown"
    origin: str = "local"
    endpoint: str | None = None
    capabilities: tuple[str, ...] = field(default_factory=tuple)
    permissions_profile: str = "default-deny"
    last_check_at: str | None = None
    last_error: str | None = None

    def __post_init__(self) -> None:
        for name in ("id", "type", "display_name", "adapter_id", "adapter_version"):
            if not getattr(self, name) or not getattr(self, name).strip():
                raise ValueError(f"{name} must be a non-empty string")
        for field_name, allowed in (
            ("install_state", INSTALL_STATES),
            ("connection_state", CONNECTION_STATES),
            ("runtime_state", RUNTIME_STATES),
            ("health_state", HEALTH_STATES),
            ("origin", ORIGINS),
        ):
            if getattr(self, field_name) not in allowed:
                raise ValueError(f"invalid {field_name}: {getattr(self, field_name)!r}")
        if self.permissions_profile == "":
            raise ValueError("permissions_profile must not be empty")
        if not isinstance(self.capabilities, tuple):
            object.__setattr__(self, "capabilities", tuple(self.capabilities))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "IntegrationRecord":
        data = dict(value)
        data["capabilities"] = tuple(data.get("capabilities", ()))
        return cls(**data)


@dataclass(frozen=True, slots=True)
class OperationResult:
    status: str
    operation_id: str
    observed_at: str = field(default_factory=utc_now)
    data: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    error: str | None = None
    evidence_refs: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.status not in OPERATION_STATUSES:
            raise ValueError(f"invalid operation status: {self.status!r}")
        if not self.operation_id.strip():
            raise ValueError("operation_id must be non-empty")
        if self.status == "error" and not self.error:
            raise ValueError("error result must include an error message")

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "operation_id": self.operation_id,
            "observed_at": self.observed_at,
            "data": dict(self.data),
            "warnings": list(self.warnings),
            "error": self.error,
            "evidence_refs": list(self.evidence_refs),
        }
