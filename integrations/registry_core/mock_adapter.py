"""Deterministic adapter used for tests and local contract demonstrations only."""

from __future__ import annotations

from typing import Any
import uuid

from .models import IntegrationRecord, OperationResult


class MockAdapter:
    adapter_id = "adapter.mock"
    adapter_version = "1.0.0"
    supported_types = frozenset({"application", "model_runtime", "tool_server", "benchmark", "project_connector"})

    def __init__(self) -> None:
        self.running: set[str] = set()
        self.fail_health = False
        self.fail_start = False
        self.fail_stop = False

    @staticmethod
    def _result(status: str, data: dict[str, Any] | None = None, error: str | None = None) -> OperationResult:
        return OperationResult(status, str(uuid.uuid4()), data=data or {}, error=error)

    def detect(self, context: dict[str, Any]) -> list[IntegrationRecord]:
        if context.get("enabled", True) is not True:
            return []
        return [IntegrationRecord(
            id="mock.local", type="application", display_name="Mock Integration",
            adapter_id=self.adapter_id, adapter_version=self.adapter_version,
            install_state="installed", connection_state="connected", runtime_state="stopped",
            health_state="unknown", origin="local",
            capabilities=("connection.health_check", "lifecycle.start", "lifecycle.stop", "logs.read"),
        )]

    def inspect(self, integration_id: str) -> dict[str, Any]:
        return {"id": integration_id, "adapter": self.adapter_id, "kind": "mock"}

    def validate_config(self, config: dict[str, Any]) -> OperationResult:
        if config.get("reject"):
            return self._result("error", error="configuration rejected")
        return self._result("success", {"valid": True})

    def connect(self, integration_id: str, config: dict[str, Any]) -> OperationResult:
        return self._result("success", {"connected": True})

    def health_check(self, integration_id: str) -> OperationResult:
        if self.fail_health:
            return self._result("error", error="mock health failure")
        return self._result("success", {"health_state": "healthy", "connection_state": "connected"})

    def capabilities(self, integration_id: str) -> tuple[str, ...]:
        return ("connection.health_check", "lifecycle.start", "lifecycle.stop", "logs.read")

    def start(self, integration_id: str) -> OperationResult:
        if self.fail_start:
            return self._result("error", error="mock start failure")
        self.running.add(integration_id)
        return self._result("success", {"running": integration_id in self.running})

    def stop(self, integration_id: str) -> OperationResult:
        if self.fail_stop:
            return self._result("error", error="mock stop failure")
        self.running.discard(integration_id)
        return self._result("success", {"running": integration_id in self.running})

    def get_logs(self, integration_id: str, cursor: str | None = None) -> dict[str, Any]:
        return {"items": [], "next_cursor": None}
