"""UAT Model Hub — model catalog (own catalog, not a mirror of AnyModel).

Each entry records provider, model_id, capabilities, context_length, prices,
currency, availability, verification status, quota status, last_checked and
source. Prices and availability are never invented: unknown values are stored
as None and treated as unknown by downstream decisions.
"""
from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .pricing import coerce_price
from .quotas import QUOTA_UNKNOWN, QuotaRecord


class CatalogError(ValueError):
    """Raised when a catalog entry is malformed."""


VERIFICATION_UNVERIFIED = "UNVERIFIED"
VERIFICATION_VERIFIED = "VERIFIED"
VERIFICATION_STATES = frozenset({VERIFICATION_UNVERIFIED, VERIFICATION_VERIFIED})

AVAILABILITY_ACTIVE = "ACTIVE"
AVAILABILITY_INACTIVE = "INACTIVE"
AVAILABILITY_UNKNOWN = "UNKNOWN"
AVAILABILITY_STATES = frozenset({
    AVAILABILITY_ACTIVE, AVAILABILITY_INACTIVE, AVAILABILITY_UNKNOWN,
})


@dataclass(frozen=True)
class ModelEntry:
    provider: str
    model_id: str
    capabilities: frozenset[str] = frozenset()
    context_length: int | None = None
    input_price: float | None = None
    output_price: float | None = None
    currency: str | None = None
    billing_unit: str | None = None
    name: str | None = None
    description: str | None = None
    availability: str = AVAILABILITY_UNKNOWN
    verification_status: str = VERIFICATION_UNVERIFIED
    quota_status: str = QUOTA_UNKNOWN
    last_checked: float | None = None
    source: str = "unknown"

    def __post_init__(self) -> None:
        if not isinstance(self.provider, str) or not self.provider.strip():
            raise CatalogError("provider is required")
        if not isinstance(self.model_id, str) or not self.model_id.strip():
            raise CatalogError("model_id is required")
        if not isinstance(self.capabilities, frozenset):
            object.__setattr__(self, "capabilities", frozenset(self.capabilities))
        if self.availability not in AVAILABILITY_STATES:
            raise CatalogError(f"invalid availability: {self.availability!r}")
        if self.verification_status not in VERIFICATION_STATES:
            raise CatalogError(f"invalid verification_status: {self.verification_status!r}")
        if self.quota_status not in ("AVAILABLE", "EXHAUSTED", "UNKNOWN"):
            raise CatalogError(f"invalid quota_status: {self.quota_status!r}")
        if self.input_price is not None and coerce_price(self.input_price) is None:
            raise CatalogError("input_price must be a finite non-negative number or None")
        if self.output_price is not None and coerce_price(self.output_price) is None:
            raise CatalogError("output_price must be a finite non-negative number or None")
        # Optional metadata: keep as None or a stripped string (never a secret).
        if self.billing_unit is not None:
            if not isinstance(self.billing_unit, str) or not self.billing_unit.strip():
                object.__setattr__(self, "billing_unit", None)
            else:
                object.__setattr__(self, "billing_unit", self.billing_unit.strip())
        if self.name is not None:
            if not isinstance(self.name, str) or not self.name.strip():
                object.__setattr__(self, "name", None)
            else:
                object.__setattr__(self, "name", self.name.strip())
        if self.description is not None:
            if not isinstance(self.description, str) or not self.description.strip():
                object.__setattr__(self, "description", None)
            else:
                object.__setattr__(self, "description", self.description.strip())

    @property
    def full_id(self) -> str:
        return f"{self.provider}/{self.model_id}"

    @property
    def price_known(self) -> bool:
        return self.input_price is not None and self.output_price is not None

    @property
    def is_free(self) -> bool:
        return (
            self.price_known
            and self.input_price == 0.0
            and self.output_price == 0.0
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model_id": self.model_id,
            "capabilities": sorted(self.capabilities),
            "context_length": self.context_length,
            "input_price": self.input_price,
            "output_price": self.output_price,
            "currency": self.currency,
            "billing_unit": self.billing_unit,
            "name": self.name,
            "description": self.description,
            "availability": self.availability,
            "verification_status": self.verification_status,
            "quota_status": self.quota_status,
            "last_checked": self.last_checked,
            "source": self.source,
        }


class ModelCatalog:
    """Immutable-ish registry of model entries keyed by provider/model_id."""

    def __init__(self, entries: Any = None) -> None:
        self._entries: dict[str, ModelEntry] = {}
        if entries is not None:
            add_all(self, entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, full_id: str) -> bool:
        return full_id in self._entries

    def get(self, full_id: str) -> ModelEntry | None:
        return self._entries.get(full_id)

    def add(self, entry: ModelEntry) -> None:
        if not isinstance(entry, ModelEntry):
            raise CatalogError("entry must be a ModelEntry")
        self._entries[entry.full_id] = entry

    def remove(self, full_id: str) -> None:
        self._entries.pop(full_id, None)

    def list(self) -> list[ModelEntry]:
        return sorted(self._entries.values(), key=lambda e: e.full_id)

    def list_full_ids(self) -> list[str]:
        return sorted(self._entries.keys())

    def free_models(self) -> list[ModelEntry]:
        return [e for e in self.list() if e.is_free and e.availability == AVAILABILITY_ACTIVE]

    def paid_models(self) -> list[ModelEntry]:
        return [e for e in self.list() if e.price_known and not e.is_free]

    def unknown_price_models(self) -> list[ModelEntry]:
        return [e for e in self.list() if not e.price_known]

    def by_provider(self, provider: str) -> list[ModelEntry]:
        return [e for e in self.list() if e.provider == provider]

    def to_dict(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self.list()]


def add_all(catalog: ModelCatalog, entries: Any) -> None:
    """Add ModelEntry objects or dicts to a catalog."""
    if isinstance(entries, ModelCatalog):
        iterable = entries.list()
    elif isinstance(entries, dict):
        iterable = entries.values()
    else:
        iterable = entries
    for item in iterable:
        if isinstance(item, ModelEntry):
            catalog.add(item)
        elif isinstance(item, Mapping):
            catalog.add(ModelEntry(**copy.deepcopy(dict(item))))
        else:
            raise CatalogError(f"unsupported catalog entry: {type(item).__name__}")