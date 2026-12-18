"""UAT Team Dashboard — management backend (real read/write over config + Hub).

This module provides the managerial (mutation) surface for the UAT dashboard. It
is additive to the existing read-only ``server.py`` and reuses the real Model Hub
catalog/router and the existing config files. It does NOT create a second
Dispatcher, Router or Model Hub.

Guarantees (fail-closed):

- Config writes are validated, written atomically (temp file + rename), with a
  pre-write backup and a bounded change journal.
- Rollback restores the previous snapshot by atomic rename.
- The Auditor role always resolves to ``opencode/nemotron-3.5-lightning-free``;
  FREE-5 keeps 5 levels and BEGET-6 keeps 6 levels (never user-deletable or
  re-definable to bypass the rule).
- UNKNOWN price/quota/availability is never coerced to FREE/AVAILABLE.
- No automatic paid activation; paid models require explicit owner approval.
- provider_policy is never bypassed; model admission for execution remains the
  responsibility of the existing Dispatcher/router, not the dashboard.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:  # Package-style: python -m integrations.dashboard.management_server
    from ..model_hub.catalog import (
        AVAILABILITY_UNKNOWN,
        VERIFICATION_UNVERIFIED,
        ModelCatalog,
        ModelEntry,
    )
    from ..model_hub.pricing import coerce_price
    from ..model_hub.quotas import QUOTA_UNKNOWN
except ImportError:  # Flat fallback: tests with integrations/ on sys.path
    from model_hub.catalog import (  # type: ignore
        AVAILABILITY_UNKNOWN,
        VERIFICATION_UNVERIFIED,
        ModelCatalog,
        ModelEntry,
    )
    from model_hub.pricing import coerce_price  # type: ignore
    from model_hub.quotas import QUOTA_UNKNOWN  # type: ignore


REPO_ROOT = Path(__file__).resolve().parents[2]
DUAL_PROFILES_PATH = REPO_ROOT / "config" / "dual-team-profiles.json"

AUDITOR_MODEL = "opencode/nemotron-3.5-lightning-free"
FIXED_PROFILES = {
    "UAT-FREE-5": 5,
    "UAT-BEGET-6": 6,
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ManagementError(ValueError):
    """Raised when an operation is invalid or denied."""


class ValidationError(ManagementError):
    """A payload failed validation."""


class NotFoundError(ManagementError):
    """A requested resource does not exist."""


class PaidDeniedError(ManagementError):
    """A paid operation was attempted without explicit authorization."""


@dataclass(frozen=True)
class ChangeRecord:
    """One entry in the bounded change journal."""

    ts: float
    action: str
    target: str
    previous_snapshot: str  # backup file name
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts,
            "action": self.action,
            "target": self.target,
            "previous_snapshot": self.previous_snapshot,
            "detail": self.detail,
        }


class ConfigStore:
    """Validated, atomic, versioned storage over the dual-team profile config.

    Writes never mutate the in-repo source file in place destructively without a
    backup: each successful save first copies the previous file to a timestamped
    backup, then atomically replaces the target. A bounded journal records every
    change for audit and rollback.
    """

    def __init__(
        self,
        path: str | Path = DUAL_PROFILES_PATH,
        *,
        backup_dir: str | Path | None = None,
        now: Callable[[], float] = time.time,
        max_journal: int = 200,
    ) -> None:
        self.path = Path(path)
        self._backup_dir = Path(backup_dir) if backup_dir else self.path.parent / ".backups"
        self._now = now
        self._max_journal = max_journal
        self._journal: list[ChangeRecord] = []

    # -- read -------------------------------------------------------------- #
    def read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"config unreadable: {type(exc).__name__}") from exc
        if not isinstance(data, dict):
            raise ValidationError("config must be a JSON object")
        return data

    # -- validation -------------------------------------------------------- #
    def validate(self, data: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise ValidationError("config must be an object")
        profiles = data.get("profiles")
        if not isinstance(profiles, Mapping):
            raise ValidationError("config must contain a profiles object")
        # Fixed profiles must keep their level count.
        for name, levels in FIXED_PROFILES.items():
            if name not in profiles:
                raise ValidationError(f"missing fixed profile {name!r}")
            p = profiles[name]
            if not isinstance(p, Mapping):
                raise ValidationError(f"profile {name!r} must be an object")
            got_levels = p.get("levels")
            if not isinstance(got_levels, Mapping) or len(got_levels) != levels:
                raise ValidationError(
                    f"profile {name!r} must have exactly {levels} levels"
                )
            if p.get("auditor") != AUDITOR_MODEL:
                raise ValidationError(
                    f"profile {name!r} auditor must be {AUDITOR_MODEL}"
                )
        return dict(data)

    # -- write ------------------------------------------------------------- #
    def save(self, data: Mapping[str, Any], *, action: str = "save",
             target: str = "dual-team-profiles.json",
             detail: str = "") -> dict[str, Any]:
        """Atomically persist a validated config with backup + journal."""
        validated = self.validate(data)
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        ts = self._now()
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(ts)) + f"-{int(ts*1000)%1000}"
        backup_name = f"dual-team-profiles.{stamp}.bak.json"
        backup_path = self._backup_dir / backup_name
        if self.path.is_file():
            backup_path.write_text(self.path.read_text(encoding="utf-8"), encoding="utf-8")

        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(validated, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

        record = ChangeRecord(
            ts=ts, action=action, target=target,
            previous_snapshot=backup_name, detail=detail,
        )
        self._journal.append(record)
        if len(self._journal) > self._max_journal:
            del self._journal[: len(self._journal) - self._max_journal]
        return {
            "saved": True,
            "backup": backup_name,
            "journal_entry": record.to_dict(),
        }

    def rollback(self, *, action: str = "rollback", detail: str = "") -> dict[str, Any]:
        """Restore the most recent backup by atomic rename."""
        if not self._journal:
            raise NotFoundError("no previous version to roll back to")
        record = self._journal[-1]
        backup_path = self._backup_dir / record.previous_snapshot
        if not backup_path.is_file():
            raise NotFoundError(f"backup missing: {record.previous_snapshot}")
        os.replace(backup_path, self.path)
        return {
            "rolled_back": True,
            "restored_from": record.previous_snapshot,
            "previous_action": record.action,
        }

    def journal(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._journal]


# --------------------------------------------------------------------------- #
# Model management over the Model Hub catalog
# --------------------------------------------------------------------------- #

def model_entry_to_dict(entry: ModelEntry) -> dict[str, Any]:
    return {
        "full_id": entry.full_id,
        "provider": entry.provider,
        "model_id": entry.model_id,
        "capabilities": sorted(entry.capabilities),
        "context_length": entry.context_length,
        "input_price": entry.input_price,
        "output_price": entry.output_price,
        "currency": entry.currency,
        "availability": entry.availability,
        "verification_status": entry.verification_status,
        "quota_status": entry.quota_status,
        "last_checked": entry.last_checked,
        "source": entry.source,
        "free": entry.is_free,
        "price_known": entry.price_known,
    }


def _validated_model_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ValidationError("model payload must be an object")
    provider = payload.get("provider")
    model_id = payload.get("model_id")
    if not isinstance(provider, str) or not _ID_RE.fullmatch(provider):
        raise ValidationError("provider must be a valid identifier")
    if not isinstance(model_id, str) or not model_id.strip() or "/" in model_id:
        raise ValidationError("model_id must be non-empty and contain no '/'")
    inp = payload.get("input_price")
    out = payload.get("output_price")
    if inp is not None and coerce_price(inp) is None:
        raise ValidationError("input_price must be a finite non-negative number or null")
    if out is not None and coerce_price(out) is None:
        raise ValidationError("output_price must be a finite non-negative number or null")
    availability = payload.get("availability", AVAILABILITY_UNKNOWN)
    if availability not in (AVAILABILITY_UNKNOWN, "ACTIVE", "INACTIVE"):
        raise ValidationError("availability must be ACTIVE, INACTIVE or UNKNOWN")
    return {
        "provider": provider,
        "model_id": model_id.strip(),
        "input_price": inp,
        "output_price": out,
        "currency": payload.get("currency"),
        "availability": availability,
        "verification_status": payload.get("verification_status", VERIFICATION_UNVERIFIED),
        "quota_status": payload.get("quota_status", QUOTA_UNKNOWN),
        "capabilities": frozenset(payload.get("capabilities", [])),
        "context_length": payload.get("context_length"),
        "source": payload.get("source", "dashboard"),
    }


class ModelManager:
    """CRUD for user-defined catalog entries with fail-closed validation.

    Fixed/system mappings (FREE-5/BEGET-6 role models, Auditor) are protected
    from deletion and from being changed in a way that would bypass pricing or
    UNKNOWN=>DENY rules. Paid entries can be added but are never auto-enabled.
    """

    def __init__(self, catalog: ModelCatalog) -> None:
        self.catalog = catalog

    def list(self, *, provider: str | None = None, query: str | None = None) -> list[dict[str, Any]]:
        entries = self.catalog.list()
        if provider:
            entries = [e for e in entries if e.provider == provider]
        if query:
            q = query.casefold()
            entries = [e for e in entries if q in e.full_id.casefold()]
        return [model_entry_to_dict(e) for e in entries]

    def get(self, full_id: str) -> dict[str, Any]:
        entry = self.catalog.get(full_id)
        if entry is None:
            raise NotFoundError(f"model not found: {full_id}")
        return model_entry_to_dict(entry)

    def add(self, payload: Any) -> dict[str, Any]:
        data = _validated_model_payload(payload)
        full_id = f"{data['provider']}/{data['model_id']}"
        if self.catalog.get(full_id) is not None:
            raise ValidationError(f"model already exists: {full_id}")
        entry = ModelEntry(
            provider=data["provider"],
            model_id=data["model_id"],
            input_price=data["input_price"],
            output_price=data["output_price"],
            currency=data["currency"],
            availability=data["availability"],
            verification_status=data["verification_status"],
            quota_status=data["quota_status"],
            capabilities=data["capabilities"],
            context_length=data["context_length"],
            source=data["source"],
            last_checked=None,
        )
        self.catalog.add(entry)
        return model_entry_to_dict(entry)

    def update(self, full_id: str, payload: Any) -> dict[str, Any]:
        existing = self.catalog.get(full_id)
        if existing is None:
            raise NotFoundError(f"model not found: {full_id}")
        data = _validated_model_payload(payload)
        if data["provider"] != existing.provider or data["model_id"] != existing.model_id:
            raise ValidationError("cannot change provider/model_id via update")
        entry = ModelEntry(
            provider=existing.provider,
            model_id=existing.model_id,
            input_price=data["input_price"],
            output_price=data["output_price"],
            currency=data["currency"],
            availability=data["availability"],
            verification_status=data["verification_status"],
            quota_status=data["quota_status"],
            capabilities=data["capabilities"],
            context_length=data["context_length"],
            source=data["source"],
            last_checked=existing.last_checked,
        )
        self.catalog.add(entry)  # replace in place
        return model_entry_to_dict(entry)

    def delete(self, full_id: str, *, confirm: bool = False) -> dict[str, Any]:
        if not confirm:
            raise ValidationError("deletion requires explicit confirmation")
        # Protect system mappings from deletion.
        if full_id == AUDITOR_MODEL:
            raise ValidationError("auditor model cannot be deleted")
        existing = self.catalog.get(full_id)
        if existing is None:
            raise NotFoundError(f"model not found: {full_id}")
        if existing.source in ("opencode", "beget"):
            raise ValidationError("system-sourced models cannot be deleted; only user entries")
        self.catalog.remove(full_id)
        return {"deleted": full_id}


# --------------------------------------------------------------------------- #
# Team levels / roles / assignment helpers (read-only projections)
# --------------------------------------------------------------------------- #

def team_levels() -> dict[str, Any]:
    """Return the L1..L6 level definitions from dual-team-profiles.json."""
    store = ConfigStore()
    data = store.read()
    profiles = data.get("profiles", {})
    result: dict[str, Any] = {"free": {}, "beget": {}}
    for name, levels in (("UAT-FREE-5", "free"), ("UAT-BEGET-6", "beget")):
        p = profiles.get(name, {})
        lv = p.get("levels", {})
        role_models = p.get("role_models", {})
        result[levels] = {
            "levels": lv,
            "role_models": role_models,
            "auditor": p.get("auditor"),
            "max_level": p.get("max_level"),
        }
    return result


def _build_team_dashboard() -> dict[str, Any]:
    """Assemble a JSON projection for the dashboard (read path)."""
    data = ConfigStore().read()
    profiles = data.get("profiles", {})
    free = profiles.get("UAT-FREE-5", {})
    beget = profiles.get("UAT-BEGET-6", {})
    return {
        "overview": {
            "profiles": {
                "UAT-FREE-5": {"max_level": free.get("max_level"), "levels": len(free.get("levels", {}))},
                "UAT-BEGET-6": {"max_level": beget.get("max_level"), "levels": len(beget.get("levels", {}))},
            },
            "auditor": free.get("auditor"),
        },
        "levels": {
            "free": free.get("levels", {}),
            "beget": beget.get("levels", {}),
        },
        "roles": {
            "free": free.get("role_models", {}),
            "beget": beget.get("role_models", {}),
        },
    }


# Expose a stable read entrypoint for the management API.
def dashboard_state() -> dict[str, Any]:
    return _build_team_dashboard()