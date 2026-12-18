"""UAT Model Hub — catalog bootstrap at server startup.

Populates the UAT Model Hub catalog from trusted, existing sources WITHOUT
inventing prices or availability:

- OpenCode: free models declared in ``config/model-routing.json``
  (``role_candidates`` ``-free`` entries) and the FREE-5 team profile. They are
  seeded as **UNKNOWN price / UNKNOWN availability / UNVERIFIED**: listed but
  NOT executable until independently confirmed. The ``-free`` suffix is a
  *label*, never proof of zero price.
- AnyModel: imported via the existing ``AnyModelCatalogSync`` +
  ``AnyModelCatalogClient`` (best effort). Price is set ONLY when the source
  provides it; absent => None => UNKNOWN => DENY.
- Beget: BEGET-6 role models seeded as DECLARED with UNKNOWN price/availability;
  never auto-enabled, always require explicit paid authorization.

Persistence: the catalog is optionally persisted to a local JSON store with
atomic write (temp file + rename) and strict validation. A corrupt store is
discarded and rebuilt from trusted seeds — it never grants execution to
unknown-price models. When persistence is disabled, imports are in-memory only
and the "survives restart" guarantee is explicitly NOT claimed.
"""
from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .catalog import (
    AVAILABILITY_UNKNOWN,
    VERIFICATION_UNVERIFIED,
    ModelCatalog,
    ModelEntry,
)
from .anymodel_sync import AnyModelCatalogSync, SyncResult
from .pricing import coerce_price
from .providers import ProviderAdapter, ProviderRegistry
from .quotas import QUOTA_UNKNOWN


REPO_ROOT = Path(__file__).resolve().parents[2]
ROUTING_JSON = REPO_ROOT / "config" / "model-routing.json"
DUAL_PROFILES_JSON = REPO_ROOT / "config" / "dual-team-profiles.json"
CATALOG_SEED_JSON = REPO_ROOT / "registry" / "catalog-seed.json"


class BootstrapError(ValueError):
    """Raised when trusted bootstrap inputs are missing or malformed."""


@dataclass(frozen=True)
class BootstrapResult:
    """Summary of a bootstrap run (counts by source)."""

    opencode: int
    anymodel: int
    beget: int
    unknown_status: int
    restored: int
    anymodel_sync: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "opencode": self.opencode,
            "anymodel": self.anymodel,
            "beget": self.beget,
            "unknown_status": self.unknown_status,
            "restored": self.restored,
            "anymodel_sync": self.anymodel_sync,
        }


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BootstrapError(f"cannot load {path.name}: {type(exc).__name__}") from exc
    if not isinstance(data, dict):
        raise BootstrapError(f"{path.name} must be a JSON object")
    return data


def _opencode_free_models() -> set[str]:
    """Return OpenCode model IDs that are *declared* free (``-free`` label).

    These are candidate IDs only. The ``-free`` suffix is NOT treated as price
    evidence; price/availability remain UNKNOWN until confirmed.
    """
    routing = _load_json(ROUTING_JSON)
    ids: set[str] = set()
    role_candidates = routing.get("role_candidates") or {}
    if isinstance(role_candidates, dict):
        for candidates in role_candidates.values():
            if not isinstance(candidates, list):
                continue
            for model in candidates:
                if (
                    isinstance(model, str)
                    and model.startswith("opencode/")
                    and model.endswith("-free")
                ):
                    ids.add(model)

    dual = _load_json(DUAL_PROFILES_JSON)
    free = (dual.get("profiles") or {}).get("UAT-FREE-5") or {}
    role_models = free.get("role_models") or {}
    if isinstance(role_models, dict):
        for model in role_models.values():
            if (
                isinstance(model, str)
                and model.startswith("opencode/")
                and model.endswith("-free")
            ):
                ids.add(model)

    auditor = free.get("auditor")
    if isinstance(auditor, str) and auditor.startswith("opencode/") and auditor.endswith("-free"):
        ids.add(auditor)
    return ids


def _beget_role_models() -> set[str]:
    """Return the BEGET-6 role models (declared, paid, UNKNOWN price)."""
    dual = _load_json(DUAL_PROFILES_JSON)
    beget = (dual.get("profiles") or {}).get("UAT-BEGET-6") or {}
    role_models = beget.get("role_models") or {}
    ids: set[str] = set()
    if isinstance(role_models, dict):
        for model in role_models.values():
            if isinstance(model, str) and model.startswith("beget/"):
                ids.add(model)
    return ids


def _declared_catalog() -> dict[str, str]:
    """Return the declared 46-model roster keyed by ``provider/model`` -> source.

    The roster is the machine-readable form of the registry Markdown docs
    (``registry/catalog-seed.json``). Every entry is DECLARED only: it is seeded
    with UNKNOWN price/availability/quota and UNVERIFIED verification. Presence
    in the roster never grants execution. A missing/malformed seed file raises
    :class:`BootstrapError` (fail-closed) rather than silently seeding an empty
    catalog.
    """
    raw = _load_json(CATALOG_SEED_JSON)
    models = raw.get("models")
    if not isinstance(models, list) or not models:
        raise BootstrapError("catalog-seed.json must contain a non-empty models list")
    roster: dict[str, str] = {}
    for item in models:
        if not isinstance(item, dict):
            continue
        provider = item.get("provider")
        model_id = item.get("model_id")
        if not isinstance(provider, str) or not isinstance(model_id, str):
            continue
        provider = provider.strip()
        model_id = model_id.strip()
        if not provider or not model_id or "/" in provider or " " in model_id:
            continue
        source = item.get("source")
        source_text = source if isinstance(source, str) and source.strip() else "registry-catalog-seed"
        roster[f"{provider}/{model_id}"] = source_text
    if not roster:
        raise BootstrapError("catalog-seed.json produced an empty roster")
    return roster


def _seed_entry(
    catalog: ModelCatalog,
    model_id: str,
    *,
    source: str,
    input_price: float | None,
    output_price: float | None,
    currency: str | None = None,
    availability: str = AVAILABILITY_UNKNOWN,
    verification: str = VERIFICATION_UNVERIFIED,
    quota: str = QUOTA_UNKNOWN,
) -> bool:
    """Insert a model if absent; returns True when newly added (no duplicates).

    ``input_price``/``output_price`` are passed explicitly (None when unconfirmed).
    The ``-free`` suffix is never converted into a zero price here.
    """
    provider, _, name = model_id.partition("/")
    if not provider or not name:
        return False
    if catalog.get(model_id) is not None:
        return False
    entry = ModelEntry(
        provider=provider,
        model_id=name,
        input_price=input_price,
        output_price=output_price,
        currency=currency,
        availability=availability,
        verification_status=verification,
        quota_status=quota,
        capabilities=frozenset({"text"}),
        context_length=None,
        last_checked=None,
        source=source,
    )
    catalog.add(entry)
    return True


def build_provider_registry() -> ProviderRegistry:
    """Register providers (keys via env resolvers; never serialized)."""
    registry = ProviderRegistry()

    def _key_env(name: str) -> Callable[[], str]:
        def resolver() -> str:
            value = os.environ.get(name)
            if not value:
                raise RuntimeError(f"{name} is not set")
            return value
        return resolver

    registry.register(ProviderAdapter(
        name="anymodel",
        base_url="https://anymodel.org/v1",
        api_key_resolver=_key_env("ANYMODEL_API_KEY"),
    ))
    registry.register(ProviderAdapter(
        name="beget",
        base_url="https://api-llm.beget.com/v1",
        api_key_resolver=_key_env("BEGET_AI_API_KEY"),
    ))
    return registry


# --------------------------------------------------------------------------- #
# Catalog persistence (atomic write + validation)
# --------------------------------------------------------------------------- #

def save_catalog(catalog: ModelCatalog, path: str | Path) -> None:
    """Atomically persist the catalog to JSON (temp file + rename)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = {"version": 1, "models": catalog.to_dict()}
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, target)


def load_catalog(path: str | Path) -> ModelCatalog | None:
    """Load a persisted catalog with validation; None on missing/corrupt.

    A corrupt or invalid store returns None (caller rebuilds from trusted seeds)
    and never grants execution to unverified/unknown-price entries.
    """
    target = Path(path)
    if not target.is_file():
        return None
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("models"), list):
        return None
    catalog = ModelCatalog()
    for item in raw["models"]:
        if not isinstance(item, dict):
            return None  # corrupt -> discard whole store
        try:
            entry = ModelEntry(**{
                "provider": item["provider"],
                "model_id": item["model_id"],
                "capabilities": frozenset(item.get("capabilities", [])),
                "context_length": item.get("context_length"),
                "input_price": item.get("input_price"),
                "output_price": item.get("output_price"),
                "currency": item.get("currency"),
                "billing_unit": item.get("billing_unit"),
                "name": item.get("name"),
                "description": item.get("description"),
                "availability": item.get("availability", AVAILABILITY_UNKNOWN),
                "verification_status": item.get("verification_status", VERIFICATION_UNVERIFIED),
                "quota_status": item.get("quota_status", QUOTA_UNKNOWN),
                "last_checked": item.get("last_checked"),
                "source": item.get("source", "unknown"),
            })
        except Exception:
            return None
        catalog.add(entry)
    return catalog


def bootstrap_catalog(
    *,
    anymodel_fetch: Callable[[], Any] | None = None,
    now: Callable[[], float] = time.time,
    persist_path: str | Path | None = None,
) -> tuple[ModelCatalog, ProviderRegistry, BootstrapResult]:
    """Build a populated catalog and provider registry.

    The catalog is seeded from the canonical declared roster (46 models:
    11 OpenCode free + 32 Beget chat + 3 AnyModel) merged with any previously
    persisted catalog. Every roster entry is seeded with UNKNOWN
    price/availability/quota and UNVERIFIED verification — presence grants no
    execution. Existing (persisted) entries are never deleted or downgraded by
    a weaker seed; a seed only fills absent IDs.

    AnyModel import is best-effort (missing key/network => nothing imported,
    nothing deleted) and runs AFTER the roster merge so previously imported
    AnyModel records survive an unavailable external API.

    If ``persist_path`` is provided, a previously persisted catalog is restored
    and merged, and the result is saved atomically; otherwise the merge is
    in-memory only.
    """
    # 1) Restore persisted catalog (if any); otherwise start empty. The full
    #    declared roster is then merged on top (insert-if-absent, never delete).
    restored = 0
    if persist_path is not None:
        existing = load_catalog(persist_path)
        if existing is not None:
            catalog = existing
            restored = len(catalog)
        else:
            catalog = ModelCatalog()
    else:
        catalog = ModelCatalog()

    # 2) Merge the canonical declared roster (46) into the catalog.
    roster = _declared_catalog()
    for full_id in sorted(roster):
        _seed_entry(catalog, full_id, source=roster[full_id],
                    input_price=None, output_price=None)

    # Seed counts reflect the declared roster (provider breakdown).
    opencode_count = sum(1 for fid in roster if fid.startswith("opencode/"))
    beget_count = sum(1 for fid in roster if fid.startswith("beget/"))

    registry = build_provider_registry()

    # 3) AnyModel sync (best effort).
    from .registry import HubRegistry
    hub_registry = HubRegistry(catalog)
    sync = AnyModelCatalogSync(hub_registry, source="anymodel", now=now)

    if anymodel_fetch is not None:
        result = sync.sync(anymodel_fetch)
    else:
        try:
            from ..opencode.provider_policy import AnyModelCatalogClient
        except ImportError:
            from provider_policy import AnyModelCatalogClient  # type: ignore
        try:
            client = AnyModelCatalogClient()
            result = sync.sync(client.fetch_raw)
        except Exception:
            result = SyncResult(source="anymodel", imported=0, updated=0,
                                skipped=0, errors=1, unavailable=True,
                                reason="catalog_client_error")

    # 4) Persist if configured (atomic).
    if persist_path is not None:
        try:
            save_catalog(catalog, persist_path)
        except OSError:
            pass  # non-fatal: keep serving in-memory

    unknown_count = sum(
        1 for e in catalog.list()
        if e.availability != "ACTIVE" or not e.price_known
    )

    return catalog, registry, BootstrapResult(
        opencode=opencode_count,
        anymodel=result.imported + result.updated,
        beget=beget_count,
        unknown_status=unknown_count,
        restored=restored,
        anymodel_sync=result.to_dict(),
    )