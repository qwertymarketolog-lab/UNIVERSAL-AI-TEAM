"""Registry orchestration with conservative lifecycle state transitions."""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any

from .adapter import AdapterLoader
from .models import IntegrationRecord, OperationResult
from .store import RegistryStore


class IntegrationRegistry:
    def __init__(self, store: RegistryStore, adapters: AdapterLoader) -> None:
        self.store = store
        self.adapters = adapters

    def register(self, record: IntegrationRecord) -> IntegrationRecord:
        adapter = self.adapters.get(record.adapter_id)
        if record.type not in adapter.supported_types:
            raise ValueError(f"adapter {record.adapter_id} does not support type {record.type}")
        if record.adapter_version != adapter.adapter_version:
            raise ValueError("record adapter_version does not match registered adapter")
        self.store.upsert(record)
        return record

    def discover(self, adapter_id: str, context: dict[str, Any] | None = None) -> tuple[IntegrationRecord, ...]:
        adapter = self.adapters.get(adapter_id)
        operation_id = self._new_id()
        try:
            discovered = adapter.detect(dict(context or {}))
        except Exception as exc:
            result = self._error(operation_id, f"{type(exc).__name__}: {exc}")
            self.store.record_operation(None, "discover", "system", result)
            raise
        accepted: list[IntegrationRecord] = []
        for record in discovered:
            if record.adapter_id != adapter_id:
                raise ValueError("adapter returned a record owned by a different adapter")
            if record.type not in adapter.supported_types:
                raise ValueError(f"adapter returned unsupported resource type: {record.type}")
            if record.adapter_version != adapter.adapter_version:
                raise ValueError("discovered record adapter_version mismatch")
            self.store.upsert(record)
            accepted.append(record)
        self.store.record_operation(
            None, "discover", "system",
            OperationResult("success", operation_id, data={"adapter_id": adapter_id, "discovered_ids": [r.id for r in accepted]}),
        )
        return tuple(accepted)

    def get(self, integration_id: str) -> IntegrationRecord:
        record = self.store.get(integration_id)
        if record is None:
            raise KeyError(f"integration not found: {integration_id}")
        return record

    def list(self) -> tuple[IntegrationRecord, ...]:
        return self.store.list()

    def inspect(self, integration_id: str) -> dict[str, Any]:
        record = self.get(integration_id)
        return self.adapters.get(record.adapter_id).inspect(integration_id)

    def health_check(self, integration_id: str, actor: str = "system") -> OperationResult:
        record = self.get(integration_id)
        result = self._invoke(record, "health_check")
        if result.status in {"success", "partial"}:
            health = result.data.get("health_state", "unknown")
            connection = result.data.get("connection_state", record.connection_state)
            if health not in {"healthy", "degraded", "unhealthy", "unknown"}:
                result = self._error(result.operation_id, "adapter returned invalid health_state")
            elif connection not in {"connected", "connecting", "disconnected", "degraded", "failed", "unknown"}:
                result = self._error(result.operation_id, "adapter returned invalid connection_state")
            else:
                self.store.upsert(replace(record, health_state=health, connection_state=connection,
                                          last_check_at=result.observed_at, last_error=result.error))
        else:
            self.store.upsert(replace(record, last_check_at=result.observed_at, last_error=result.error or result.status))
        self.store.record_operation(integration_id, "health_check", actor, result)
        return result

    def start(self, integration_id: str, actor: str = "system") -> OperationResult:
        record = self.get(integration_id)
        if record.runtime_state != "stopped":
            result = self._error(self._new_id(), f"start requires stopped state; observed {record.runtime_state}")
        elif "lifecycle.start" not in record.capabilities:
            result = OperationResult("unsupported", self._new_id(), error="adapter did not advertise lifecycle.start")
        else:
            result = self._invoke(record, "start")
            if result.status == "success" and result.data.get("running") is True:
                self.store.upsert(replace(record, runtime_state="running", last_error=None))
            elif result.status == "success":
                result = self._error(result.operation_id, "adapter did not verify running state")
        if result.status != "success":
            self.store.upsert(replace(record, last_error=result.error or result.status))
        self.store.record_operation(integration_id, "start", actor, result)
        return result

    def stop(self, integration_id: str, actor: str = "system") -> OperationResult:
        record = self.get(integration_id)
        if record.runtime_state != "running":
            result = self._error(self._new_id(), f"stop requires running state; observed {record.runtime_state}")
        elif "lifecycle.stop" not in record.capabilities:
            result = OperationResult("unsupported", self._new_id(), error="adapter did not advertise lifecycle.stop")
        else:
            result = self._invoke(record, "stop")
            if result.status == "success" and result.data.get("running") is False:
                self.store.upsert(replace(record, runtime_state="stopped", last_error=None))
            elif result.status == "success":
                result = self._error(result.operation_id, "adapter did not verify stopped state")
        if result.status != "success":
            self.store.upsert(replace(record, last_error=result.error or result.status))
        self.store.record_operation(integration_id, "stop", actor, result)
        return result

    def _invoke(self, record: IntegrationRecord, method: str) -> OperationResult:
        adapter = self.adapters.get(record.adapter_id)
        operation_id = self._new_id()
        try:
            raw = getattr(adapter, method)(record.id)
            if not isinstance(raw, OperationResult):
                raise TypeError(f"adapter {method} must return OperationResult")
            return raw
        except Exception as exc:
            return self._error(operation_id, f"{type(exc).__name__}: {exc}")

    @staticmethod
    def _new_id() -> str:
        return str(uuid.uuid4())

    @staticmethod
    def _error(operation_id: str, message: str) -> OperationResult:
        return OperationResult(status="error", operation_id=operation_id, error=message)
