"""Registry orchestration with conservative lifecycle state transitions."""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any, Mapping

from .adapter import AdapterLoader
from .models import IntegrationRecord, OperationResult
from .store import OperationIdConflictError, RegistryStore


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
        # RegistryStore enforces stable ownership for an existing integration ID.
        self.store.upsert(record)
        return record

    def discover(
        self, adapter_id: str, context: dict[str, Any] | None = None
    ) -> tuple[IntegrationRecord, ...]:
        adapter = self.adapters.get(adapter_id)
        operation_id = self._new_id()
        try:
            discovered = adapter.detect(dict(context or {}))
            if not isinstance(discovered, (list, tuple)):
                raise TypeError("adapter detect must return a list or tuple of IntegrationRecord")
            accepted: list[IntegrationRecord] = []
            seen_ids: set[str] = set()
            for record in discovered:
                if not isinstance(record, IntegrationRecord):
                    raise TypeError("adapter detect returned a non-IntegrationRecord value")
                if record.adapter_id != adapter_id:
                    raise ValueError("adapter returned a record owned by a different adapter")
                if record.type not in adapter.supported_types:
                    raise ValueError(
                        f"adapter returned unsupported resource type: {record.type}"
                    )
                if record.adapter_version != adapter.adapter_version:
                    raise ValueError("discovered record adapter_version mismatch")
                if record.id in seen_ids:
                    raise ValueError(f"adapter returned duplicate integration ID: {record.id}")
                seen_ids.add(record.id)
                accepted.append(record)

            result = OperationResult(
                "success",
                operation_id,
                data={
                    "adapter_id": adapter_id,
                    "discovered_ids": [record.id for record in accepted],
                },
            )
            # Snapshot records and the success journal row are one SQLite transaction.
            self.store.commit_discovery(adapter_id, accepted, result)
            return tuple(accepted)
        except Exception as exc:
            error = self._error(self._new_id(), f"{type(exc).__name__}: {exc}")
            self.store.record_operation(None, "discover", "system", error)
            raise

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

    def health_check(
        self, integration_id: str, actor: str = "system"
    ) -> OperationResult:
        record = self.get(integration_id)
        result = self._invoke(record, "health_check")
        if result.status in {"success", "partial"}:
            # Adapter output is untrusted: validate its container and field types
            # before using membership checks or persisting any reported state.
            if not isinstance(result.data, Mapping):
                result = self._error(
                    result.operation_id, "adapter returned invalid health-check data"
                )
            else:
                health = result.data.get("health_state", "unknown")
                connection = result.data.get("connection_state", "unknown")
                if not isinstance(health, str) or health not in {
                    "healthy", "degraded", "unhealthy", "unknown"
                }:
                    result = self._error(
                        result.operation_id, "adapter returned invalid health_state"
                    )
                elif not isinstance(connection, str) or connection not in {
                    "connected", "connecting", "disconnected", "degraded", "failed", "unknown"
                }:
                    result = self._error(
                        result.operation_id, "adapter returned invalid connection_state"
                    )

        if result.status in {"success", "partial"}:
            updated = replace(
                record,
                health_state=result.data.get("health_state", "unknown"),
                connection_state=result.data.get("connection_state", "unknown"),
                last_check_at=result.observed_at,
                last_error=result.error,
            )
        else:
            # A failed check is not proof that the integration is unhealthy.
            # It invalidates the prior observation and returns health to UNKNOWN.
            updated = replace(
                record,
                health_state="unknown",
                connection_state="unknown",
                last_check_at=result.observed_at,
                last_error=result.error or result.status,
            )
        return self._commit_operation(
            record, updated, "health_check", actor, result
        )

    def start(self, integration_id: str, actor: str = "system") -> OperationResult:
        record = self.get(integration_id)
        if record.runtime_state != "stopped":
            result = self._error(
                self._new_id(),
                f"start requires stopped state; observed {record.runtime_state}",
            )
        elif "lifecycle.start" not in record.capabilities:
            result = OperationResult(
                "unsupported", self._new_id(),
                error="adapter did not advertise lifecycle.start",
            )
        else:
            result = self._invoke(record, "start")
            if result.status == "success" and result.data.get("running") is True:
                updated = replace(record, runtime_state="running", last_error=None)
                return self._commit_operation(record, updated, "start", actor, result)
            if result.status == "success":
                result = self._error(
                    result.operation_id, "adapter did not verify running state"
                )
        updated = replace(record, last_error=result.error or result.status)
        return self._commit_operation(record, updated, "start", actor, result)

    def stop(self, integration_id: str, actor: str = "system") -> OperationResult:
        record = self.get(integration_id)
        if record.runtime_state != "running":
            result = self._error(
                self._new_id(),
                f"stop requires running state; observed {record.runtime_state}",
            )
        elif "lifecycle.stop" not in record.capabilities:
            result = OperationResult(
                "unsupported", self._new_id(),
                error="adapter did not advertise lifecycle.stop",
            )
        else:
            result = self._invoke(record, "stop")
            if result.status == "success" and result.data.get("running") is False:
                updated = replace(record, runtime_state="stopped", last_error=None)
                return self._commit_operation(record, updated, "stop", actor, result)
            if result.status == "success":
                result = self._error(
                    result.operation_id, "adapter did not verify stopped state"
                )
        updated = replace(record, last_error=result.error or result.status)
        return self._commit_operation(record, updated, "stop", actor, result)

    def _commit_operation(
        self,
        original: IntegrationRecord,
        updated: IntegrationRecord,
        action: str,
        actor: str,
        result: OperationResult,
    ) -> OperationResult:
        try:
            self.store.upsert_and_record_operation(updated, action, actor, result)
            return result
        except OperationIdConflictError:
            # Never apply a state transition when the adapter reuses a journal ID.
            conflict = self._error(
                self._new_id(), "adapter returned an operation_id that was already recorded"
            )
            if action == "health_check":
                fallback = replace(
                    original,
                    health_state="unknown",
                    connection_state="unknown",
                    last_check_at=conflict.observed_at,
                    last_error=conflict.error,
                )
            else:
                fallback = replace(original, last_error=conflict.error)
            self.store.upsert_and_record_operation(fallback, action, actor, conflict)
            return conflict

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
