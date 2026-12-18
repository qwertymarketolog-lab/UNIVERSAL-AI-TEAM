"""AnyModel → UAT Model Hub catalog sync (automatic import).

AnyModel is an EXTERNAL source for the UAT Model Hub — never a replacement for
it. The Hub owns the canonical catalog and routing; AnyModel models are imported
into it as ordinary provider entries.

Reuses the existing ``AnyModelCatalogClient`` transport (from
``integrations/opencode/provider_policy.py``) — no second AnyModel client.

Design rules (fail-closed):
- The importer never invents endpoints, prices, capabilities or availability.
- Missing price => None => UNKNOWN price => DENY on the free route.
- Missing quota/availability => UNKNOWN => DENY.
- A temporary source error NEVER deletes existing models (partial import only).
- Unknown fields are never used to overwrite known values with empty/None.
- No capability is set unless the source provides it.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .catalog import (
    AVAILABILITY_ACTIVE,
    AVAILABILITY_INACTIVE,
    AVAILABILITY_UNKNOWN,
    VERIFICATION_UNVERIFIED,
    VERIFICATION_VERIFIED,
    ModelCatalog,
)
from .pricing import coerce_price
from .quotas import QUOTA_UNKNOWN
from .registry import HubRegistry, RegistryRecord

try:  # Package-style: python -m integrations.model_hub.server
    from ..opencode.provider_policy import CatalogError, VALID_BILLING_UNITS
except ImportError:  # Flat fallback: tests with integrations/opencode on sys.path
    from provider_policy import CatalogError, VALID_BILLING_UNITS  # type: ignore


class SyncError(ValueError):
    """Raised when a catalog sync fails or produces invalid data."""


# Capabilities we will only record when the source explicitly provides them.
SUPPORTED_CAPABILITIES = frozenset({
    "text", "vision", "image", "video", "audio", "tools", "embedding",
    "reranking",
})


@dataclass(frozen=True)
class SyncResult:
    """Outcome of one sync run (no fabricated details)."""

    source: str
    imported: int
    updated: int
    skipped: int
    errors: int
    stale: bool = False
    unavailable: bool = False
    reason: str | None = None
    details: Mapping[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "imported": self.imported,
            "updated": self.updated,
            "skipped": self.skipped,
            "errors": self.errors,
            "stale": self.stale,
            "unavailable": self.unavailable,
            "reason": self.reason,
            "details": dict(self.details) if self.details else None,
        }


def _normalize_model_id(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def _capabilities(raw: Any) -> frozenset[str]:
    if isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset(
            c.casefold() for c in raw
            if isinstance(c, str) and c.strip().casefold() in SUPPORTED_CAPABILITIES
        )
    if isinstance(raw, str) and raw.strip():
        return frozenset({raw.strip().casefold()}) & SUPPORTED_CAPABILITIES
    return frozenset()


def _first_billing_unit(item: Mapping) -> str | None:
    """Return a known billing unit string from several common shapes, or None.

    Never invents a unit; only returns a value that is present AND recognized
    in ``VALID_BILLING_UNITS``.
    """
    unit = item.get("billing_unit") or item.get("unit")
    if unit is None and isinstance(item.get("billing"), Mapping):
        unit = item["billing"].get("unit")
    if unit is None and isinstance(item.get("pricing"), Mapping):
        unit = item["pricing"].get("unit")
    if not isinstance(unit, str) or not unit.strip():
        return None
    unit = unit.strip()
    return unit if unit in VALID_BILLING_UNITS else None


def _availability(raw: Any) -> str:
    if not isinstance(raw, str):
        return AVAILABILITY_UNKNOWN
    value = raw.strip().upper()
    if value in ("ACTIVE", "AVAILABLE", "ENABLED"):
        return AVAILABILITY_ACTIVE
    if value in ("INACTIVE", "DISABLED", "DEPRECATED", "UNAVAILABLE", "OFFLINE"):
        return AVAILABILITY_INACTIVE
    return AVAILABILITY_UNKNOWN


def _verification(raw: Any) -> str:
    if not isinstance(raw, str):
        return VERIFICATION_UNVERIFIED
    value = raw.strip().upper()
    if value in ("VERIFIED", "CONFIRMED"):
        return VERIFICATION_VERIFIED
    return VERIFICATION_UNVERIFIED


def _quota(raw: Any) -> str:
    if not isinstance(raw, str):
        return QUOTA_UNKNOWN
    value = raw.strip().upper()
    if value in ("AVAILABLE", "EXHAUSTED", "UNKNOWN"):
        return value
    return QUOTA_UNKNOWN


def _context_length(raw: Any) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = int(raw)
    return value if value > 0 else None


def parse_anymodel_catalog_response(raw: Any) -> list[dict[str, Any]]:
    """Tolerantly parse a raw AnyModel catalog response into entry dicts.

    Accepts several common shapes WITHOUT inventing fields:
    - ``{"source_endpoint":..., "fetched_at":..., "models": [...] }`` (rich,
      the shape understood by AnyModelCatalogClient/validate_anymodel_catalog);
    - ``{"data": [ ... ]}`` (OpenAI-like list);
    - a top-level list of model objects.

    Returns a list of normalized per-model dicts with only the fields that were
    actually present. This does NOT perform inference or fabricate values.
    """
    if not isinstance(raw, (dict, list)):
        raise SyncError("anymodel catalog response must be a JSON object or list")

    if isinstance(raw, list):
        models = raw
    elif isinstance(raw, Mapping):
        if isinstance(raw.get("models"), list):
            models = raw["models"]
        elif isinstance(raw.get("data"), list):
            models = raw["data"]
        else:
            raise SyncError("anymodel catalog response has no models/data list")
    else:
        models = []

    out: list[dict[str, Any]] = []
    for item in models:
        if not isinstance(item, Mapping):
            continue
        entry: dict[str, Any] = {}
        # model id: try 'id' or 'model' (Anymodel often uses nested 'id').
        model_id = _normalize_model_id(item.get("id"))
        if model_id is None:
            model_id = _normalize_model_id(item.get("model_id"))
        if model_id is None:
            # Skip without model id; never invent one.
            continue
        entry["model_id"] = model_id

        # provider: fall back to 'anymodel'.
        provider = item.get("provider") or item.get("owner") or "anymodel"
        entry["provider"] = provider if isinstance(provider, str) and provider.strip() else "anymodel"

        if isinstance(item.get("name"), str):
            entry["name"] = item["name"]
        if isinstance(item.get("description"), str):
            entry["description"] = item["description"]

        # billing unit: only a known unit is preserved (never invented).
        unit = _first_billing_unit(item)
        if unit is not None:
            entry["billing_unit"] = unit

        cap_raw = item.get("capabilities") or item.get("modalities") or item.get("capability")
        caps = _capabilities(cap_raw)
        if caps:
            entry["capabilities"] = caps

        cl = _context_length(item.get("context_length") or item.get("context_window") or item.get("max_context"))
        if cl is not None:
            entry["context_length"] = cl

        # pricing: input/output. Never infer free from absence.
        inp = coerce_price(item.get("input_price") if item.get("input_price") is not None else item.get("input_coefficient"))
        out_price = coerce_price(item.get("output_price") if item.get("output_price") is not None else item.get("output_coefficient"))
        if inp is not None:
            entry["input_price"] = inp
        if out_price is not None:
            entry["output_price"] = out_price
        currency = item.get("currency")
        if isinstance(currency, str) and currency.strip():
            entry["currency"] = currency.strip().upper()

        entry["availability"] = _availability(item.get("availability") or item.get("status"))
        entry["verification_status"] = _verification(item.get("verification_status") or item.get("verified"))
        entry["quota_status"] = _quota(item.get("quota_status") or item.get("quota"))

        if isinstance(item.get("pricing"), Mapping):
            p = item["pricing"]
            pi = coerce_price(p.get("input") if p.get("input") is not None else p.get("input_coefficient"))
            po = coerce_price(p.get("output") if p.get("output") is not None else p.get("output_coefficient"))
            if pi is not None:
                entry["input_price"] = pi
            if po is not None:
                entry["output_price"] = po
        out.append(entry)
    return out


class AnyModelCatalogSync:
    """Imports AnyModel catalog data into the UAT Model Hub catalog.

    ``fetch_catalog`` is a callable returning a raw catalog response (dict/list)
    — in production it wraps ``AnyModelCatalogClient.fetch_raw()``. This keeps
    the sync testable and avoids inventing endpoints or bypassing auth.
    """

    def __init__(
        self,
        registry: HubRegistry,
        *,
        source: str = "anymodel",
        now: Callable[[], float] = time.time,
    ) -> None:
        self.registry = registry
        self.source = source
        self._now = now

    def sync(self, fetch_catalog: Callable[[], Any]) -> SyncResult:
        """Fetch, parse and import the AnyModel catalog (partial import).

        On any source failure, returns a SyncResult with ``unavailable=True`` /
        ``stale=True`` as appropriate and does NOT delete existing models.
        """
        try:
            raw = fetch_catalog()
        except CatalogError as exc:
            reason = getattr(exc, "reason", None)
            details = getattr(exc, "details", None)
            return SyncResult(source=self.source, imported=0, updated=0, skipped=0,
                              errors=1, unavailable=True,
                              reason=reason if isinstance(reason, str) and reason else "catalog_error",
                              details=details if isinstance(details, Mapping) else None)
        except Exception:
            return SyncResult(source=self.source, imported=0, updated=0, skipped=0,
                              errors=1, unavailable=True, reason="catalog_error")

        try:
            entries = parse_anymodel_catalog_response(raw)
        except SyncError:
            return SyncResult(source=self.source, imported=0, updated=0, skipped=0,
                              errors=1, unavailable=True, reason="invalid_response")

        imported = 0
        updated = 0
        skipped = 0
        for entry in entries:
            rec = RegistryRecord(
                provider=entry["provider"],
                model_id=entry["model_id"],
                input_price=entry.get("input_price"),
                output_price=entry.get("output_price"),
                currency=entry.get("currency"),
                billing_unit=entry.get("billing_unit"),
                name=entry.get("name"),
                description=entry.get("description"),
                availability=entry.get("availability", AVAILABILITY_UNKNOWN),
                verification_status=entry.get("verification_status", VERIFICATION_UNVERIFIED),
                quota_status=entry.get("quota_status", QUOTA_UNKNOWN),
                capabilities=entry.get("capabilities", frozenset()),
                context_length=entry.get("context_length"),
                source=self.source,
            )
            full_id = f"{entry['provider']}/{entry['model_id']}"
            had = self.registry.catalog.get(full_id) is not None
            try:
                self.registry.register_model(rec, now=self._now)
            except Exception:  # noqa: BLE001 - bounded per-entry failure
                skipped += 1
                continue
            if had:
                updated += 1
            else:
                imported += 1
        return SyncResult(source=self.source, imported=imported, updated=updated,
                          skipped=skipped, errors=0, stale=False, unavailable=False)

    def build_anymodel_catalog_client(self, *, env: Mapping[str, str] | None = None,
                                      base_url: str = "https://anymodel.org/v1",
                                      timeout: float = 10.0):
        """Construct the EXISTING AnyModelCatalogClient (no new client)."""
        try:
            from ..opencode.provider_policy import AnyModelCatalogClient
        except ImportError:
            from provider_policy import AnyModelCatalogClient  # type: ignore
        return AnyModelCatalogClient(base_url=base_url, env=env, timeout=timeout)