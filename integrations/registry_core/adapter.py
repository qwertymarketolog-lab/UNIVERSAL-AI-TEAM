"""Explicit adapter registration. No implicit imports or executable plugin scan."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .models import IntegrationRecord, OperationResult


@runtime_checkable
class IntegrationAdapter(Protocol):
    adapter_id: str
    adapter_version: str
    supported_types: frozenset[str]

    def detect(self, context: dict[str, Any]) -> list[IntegrationRecord]: ...
    def inspect(self, integration_id: str) -> dict[str, Any]: ...
    def validate_config(self, config: dict[str, Any]) -> OperationResult: ...
    def connect(self, integration_id: str, config: dict[str, Any]) -> OperationResult: ...
    def health_check(self, integration_id: str) -> OperationResult: ...
    def capabilities(self, integration_id: str) -> tuple[str, ...]: ...
    def start(self, integration_id: str) -> OperationResult: ...
    def stop(self, integration_id: str) -> OperationResult: ...
    def get_logs(self, integration_id: str, cursor: str | None = None) -> dict[str, Any]: ...


class AdapterLoader:
    """Allowlisted in-process adapter registry; loading never imports arbitrary paths."""

    def __init__(self) -> None:
        self._adapters: dict[str, IntegrationAdapter] = {}

    def register(self, adapter: IntegrationAdapter) -> None:
        required = (
            "adapter_id", "adapter_version", "supported_types", "detect", "inspect",
            "validate_config", "connect", "health_check", "capabilities", "start", "stop", "get_logs",
        )
        missing = [name for name in required if not hasattr(adapter, name)]
        if missing:
            raise TypeError(f"adapter missing required members: {', '.join(missing)}")
        if not adapter.adapter_id.strip() or not adapter.adapter_version.strip():
            raise ValueError("adapter_id and adapter_version must be non-empty")
        if adapter.adapter_id in self._adapters:
            raise ValueError(f"adapter already registered: {adapter.adapter_id}")
        self._adapters[adapter.adapter_id] = adapter

    def get(self, adapter_id: str) -> IntegrationAdapter:
        try:
            return self._adapters[adapter_id]
        except KeyError as exc:
            raise KeyError(f"adapter not registered: {adapter_id}") from exc

    def list_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._adapters))
