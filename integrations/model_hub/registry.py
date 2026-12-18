"""UAT Model Hub — registry (registration and update of models/providers).

Reuses the model catalog and provider registry, and can ingest catalog data
from an external source (e.g. AnyModel) via provider_policy when supplied, but
does NOT depend on AnyModel for its own operation.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .catalog import (
    AVAILABILITY_ACTIVE,
    VERIFICATION_UNVERIFIED,
    ModelCatalog,
    ModelEntry,
)
from .providers import ProviderRegistry


class RegistryError(ValueError):
    """Raised when model registration/update is invalid."""


@dataclass(frozen=True)
class RegistryRecord:
    """A single model registration/update payload."""

    provider: str
    model_id: str
    input_price: float | None = None
    output_price: float | None = None
    currency: str | None = None
    billing_unit: str | None = None
    name: str | None = None
    description: str | None = None
    availability: str = "UNKNOWN"
    verification_status: str = VERIFICATION_UNVERIFIED
    quota_status: str = "UNKNOWN"
    capabilities: frozenset[str] = frozenset()
    context_length: int | None = None
    source: str = "manual"

    def to_entry(self, last_checked: float) -> ModelEntry:
        return ModelEntry(
            provider=self.provider,
            model_id=self.model_id,
            input_price=self.input_price,
            output_price=self.output_price,
            currency=self.currency,
            billing_unit=self.billing_unit,
            name=self.name,
            description=self.description,
            availability=self.availability,
            verification_status=self.verification_status,
            quota_status=self.quota_status,
            capabilities=self.capabilities,
            context_length=self.context_length,
            source=self.source,
            last_checked=last_checked,
        )


class HubRegistry:
    """Own registration/update service over the ModelCatalog."""

    def __init__(self, catalog: ModelCatalog | None = None) -> None:
        self.catalog = catalog or ModelCatalog()

    def register_model(self, record: RegistryRecord, *,
                       now: Callable[[], float] = time.time) -> ModelEntry:
        if not isinstance(record, RegistryRecord):
            raise RegistryError("record must be a RegistryRecord")
        entry = record.to_entry(now())
        self.catalog.add(entry)
        return entry

    def update_model(self, full_id: str, **updates: Any) -> ModelEntry | None:
        existing = self.catalog.get(full_id)
        if existing is None:
            return None
        data = existing.to_dict()
        for key, value in updates.items():
            if key not in data:
                raise RegistryError(f"unknown field: {key!r}")
            data[key] = value
        if "capabilities" in updates:
            data["capabilities"] = frozenset(updates["capabilities"])
        new_entry = ModelEntry(**data)
        self.catalog.add(new_entry)
        return new_entry

    def ingest_catalog_dict(self, payload: Mapping[str, Any], *,
                            now: Callable[[], float] = time.time) -> int:
        """Register models from a raw catalog mapping (provider->entries)."""
        count = 0
        for provider, entries in payload.items():
            if not isinstance(entries, dict):
                raise RegistryError("catalog payload must map provider -> {model_id: entry}")
            for model_id, raw in entries.items():
                if not isinstance(model_id, str) or not isinstance(raw, Mapping):
                    continue
                rec = RegistryRecord(
                    provider=provider,
                    model_id=model_id,
                    input_price=raw.get("input_price"),
                    output_price=raw.get("output_price"),
                    currency=raw.get("currency"),
                    billing_unit=raw.get("billing_unit"),
                    name=raw.get("name"),
                    description=raw.get("description"),
                    availability=raw.get("availability", "UNKNOWN"),
                    verification_status=raw.get("verification_status", VERIFICATION_UNVERIFIED),
                    quota_status=raw.get("quota_status", "UNKNOWN"),
                    capabilities=frozenset(raw.get("capabilities", [])),
                    context_length=raw.get("context_length"),
                    source=raw.get("source", "ingested"),
                )
                self.register_model(rec, now=now)
                count += 1
        return count