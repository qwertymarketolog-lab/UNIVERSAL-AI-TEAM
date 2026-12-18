"""Provider admission and pricing policy for the OpenCode dispatcher.

This module is deliberately independent from ``dispatcher.py`` (no circular
imports). It implements a fail-closed provider/pricing gate:

- ``opencode`` models are admitted only when the existing free-model policy
  proves them free (``free_models`` allow-list or ``*-free`` suffix).
- ``anymodel`` models are admitted only when ALL of the following hold:
  * the model is present and ``active`` in the fresh OpenCode runtime;
  * a catalog from the trusted AnyModel endpoint was supplied;
  * the catalog is fresh (not older than the configured max age);
  * the catalog entry ID matches the OpenCode ``modelID`` exactly;
  * the entry is ``active``;
  * the billing unit is a known unit;
  * both input and output coefficients are numeric and exactly zero.

Unknown providers, unknown prices, malformed catalogs, stale catalogs, missing
API keys and unavailable APIs are denied. Model names are never used as proof
of free pricing.

Scope: this module gates the OpenCode Dispatcher (verified-free OpenCode and
zero-priced AnyModel only). Paid Beget execution belongs exclusively to the
Model Hub gateway, where its live catalog, explicit approval and task budget
are checked. Do not add Beget here: doing so would bypass that execution path.

Secrets:
- ``ANYMODEL_API_KEY`` is read from the process environment only.
- The key is never stored in ``repr``, logs, error text or returned diagnostics.
"""
from __future__ import annotations

import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from typing import Any, Callable

OPENCODE_PROVIDER = "opencode"
ANYMODEL_PROVIDER = "anymodel"
ALLOWED_PROVIDERS = frozenset({OPENCODE_PROVIDER, ANYMODEL_PROVIDER})

ANYMODEL_TRUSTED_ENDPOINT = "https://anymodel.org/v1"
ANYMODEL_API_KEY_ENV = "ANYMODEL_API_KEY"
DEFAULT_MAX_CATALOG_AGE_SECONDS = 900
MAX_FUTURE_SKEW_SECONDS = 300

# A billing unit must be explicitly known. Unknown units are rejected even
# when the coefficients happen to be zero, because the unit semantics would be
# unverified.
VALID_BILLING_UNITS = frozenset({
    "per_token",
    "per_1k_tokens",
    "per_1m_tokens",
    "per_million_tokens",
})

# Automatic AnyModel router aliases are always forbidden; only explicit
# catalog model IDs may be used.
ANYMODEL_ROUTER_ALIASES = frozenset({"auto", "router", "any", "*"})


class CatalogError(Exception):
    """Safe catalog failure carrying a machine-readable reason code.

    ``reason`` is safe to surface in diagnostics. The exception message must
    never contain the API key or raw provider responses. ``details`` (optional)
    carries a small, fixed set of non-secret metadata (e.g. a Cloudflare Ray ID,
    error code/category, retryable flag) — never secrets or the full body.
    """

    def __init__(
        self,
        reason: str,
        message: str | None = None,
        *,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.reason = reason
        self.details = details
        super().__init__(message or reason)


# Safe, human-readable labels for machine reason codes. Never include secrets,
# the Authorization header, or raw provider responses.
CATALOG_ERROR_LABELS: Mapping[str, str] = {
    "api_key_missing": "AnyModel API key is not configured",
    "invalid_key": "AnyModel rejected the API key (401)",
    "account_blocked": "AnyModel account is blocked",
    "account_inactive": "AnyModel account is inactive",
    "account_under_review": "AnyModel account is under review",
    "forbidden_unknown": "AnyModel access forbidden (403)",
    "cloudflare_browser_signature_banned": "Cloudflare blocked the request with browser-signature ban (error 1010)",
    "rate_limited": "AnyModel rate limit exceeded (429)",
    "http_404": "AnyModel endpoint not found (404)",
    "network_error": "AnyModel network error",
    "catalog_unavailable": "AnyModel catalog unavailable",
    "catalog_malformed": "AnyModel catalog response is malformed",
    "catalog_stale": "AnyModel catalog is stale",
    "catalog_untrusted_endpoint": "AnyModel catalog came from an untrusted endpoint",
}


def catalog_error_label(reason: str | None) -> str:
    """Return a safe human label for a machine reason code (never a secret)."""
    if not isinstance(reason, str) or not reason:
        return "unknown"
    return CATALOG_ERROR_LABELS.get(reason, reason)


def _decode_bounded(raw: Any, *, max_bytes: int) -> str:
    """Decode a bounded raw body into text, or '' on failure.

    Only used to classify error bodies by known keywords. Never returns or
    stores the API key, the Authorization header, or the full provider body.
    """
    if isinstance(raw, str):
        return raw[:max_bytes]
    if isinstance(raw, bytearray):
        raw = bytes(raw)
    if not isinstance(raw, bytes):
        return ""
    try:
        return raw[:max_bytes].decode("utf-8", errors="replace")
    except Exception:
        return ""


# Cloudflare 1010 safe metadata fields we are willing to surface (non-secret).
_CLOUDFLARE_SAFE_FIELDS = (
    "error_code",
    "error_name",
    "error_category",
    "retryable",
    "owner_action_required",
    "ray_id",
    "ray",
)


def _extract_cloudflare_block(body_text: str) -> Mapping[str, Any] | None:
    """Detect a Cloudflare 1010 browser-signature ban and return safe metadata.

    Returns None unless the body indicates Cloudflare error 1010 /
    ``browser_signature_banned``. The returned mapping contains only a small,
    fixed set of non-secret fields (Ray ID, error code/name/category, retryable,
    owner_action_required). Never includes the API key, Authorization header, or
    the full provider body.
    """
    if not isinstance(body_text, str) or not body_text:
        return None
    lowered = body_text.casefold()
    # The specific Cloudflare error_name is the deterministic signal. We do NOT
    # rely on the generic word "blocked", which would misclassify an account
    # block as a Cloudflare ban (and vice versa).
    if "browser_signature_banned" not in lowered:
        return None
    details: dict[str, Any] = {"error_name": "browser_signature_banned"}
    try:
        parsed = json.loads(body_text)
    except (ValueError, TypeError):
        parsed = None
    if isinstance(parsed, Mapping):
        for key in _CLOUDFLARE_SAFE_FIELDS:
            if key in parsed and isinstance(parsed[key], (str, int, bool, float)):
                details[key] = parsed[key]
    return details


def _classify_http_response(
    status: int, body_text: str
) -> tuple[str, Mapping[str, Any] | None]:
    """Classify an HTTP response, returning (reason, safe_details_or_None).

    Cloudflare 1010 detection runs FIRST so it is never misclassified as
    ``account_blocked`` on the strength of an incidental "blocked" keyword.
    """
    cloudflare = _extract_cloudflare_block(body_text)
    if cloudflare is not None:
        return "cloudflare_browser_signature_banned", cloudflare
    return _classify_http_status(status, body_text), None


def _classify_http_status(status: int, body_text: str) -> str:
    """Map an HTTP status + safe body text to a machine-readable reason code.

    Keywords are checked case-insensitively on known, non-secret terms only.
    401 => invalid_key; 429 => rate_limited; 404 => http_404; 403 is further
    split by body keyword; anything else => catalog_unavailable.
    """
    text = (body_text or "").casefold()
    if status == 401:
        return "invalid_key"
    if status == 429:
        return "rate_limited"
    if status == 404:
        return "http_404"
    if status == 403:
        if "blocked" in text:
            return "account_blocked"
        if "inactive" in text:
            return "account_inactive"
        if "review" in text:
            return "account_under_review"
        return "forbidden_unknown"
    return "catalog_unavailable"


@dataclass(frozen=True)
class AnyModelEntry:
    model_id: str
    active: bool
    billing_unit: str
    input_coefficient: float | None
    output_coefficient: float | None


@dataclass(frozen=True)
class AnyModelCatalog:
    source_endpoint: str
    fetched_at: datetime
    entries: Mapping[str, AnyModelEntry]

    def is_fresh(
        self,
        now: datetime | None = None,
        max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
    ) -> bool:
        current = _as_utc(now)
        age = (current - self.fetched_at).total_seconds()
        if age > max_age_seconds:
            return False
        if age < -MAX_FUTURE_SKEW_SECONDS:
            return False
        return True


@dataclass(frozen=True)
class AdmissionDecision:
    allowed: bool
    reason: str
    provider: str | None
    model_id: str | None
    pricing_status: str
    catalog_fetched_at: str | None = None
    billing_unit: str | None = None
    input_coefficient: float | None = None
    output_coefficient: float | None = None


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if not isinstance(value, datetime):
        raise TypeError("now must be a datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise CatalogError("catalog_malformed")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise CatalogError("catalog_malformed") from None
    if parsed.tzinfo is None:
        raise CatalogError("catalog_malformed")
    return parsed.astimezone(timezone.utc)


def normalize_endpoint(value: Any) -> str:
    """Normalize and validate an HTTPS endpoint without credentials/query."""
    if not isinstance(value, str) or not value.strip():
        raise CatalogError("catalog_untrusted_endpoint")
    text = value.strip()
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme.casefold() != "https":
        raise CatalogError("catalog_untrusted_endpoint")
    if parsed.username is not None or parsed.password is not None:
        raise CatalogError("catalog_untrusted_endpoint")
    if parsed.query or parsed.fragment:
        raise CatalogError("catalog_untrusted_endpoint")
    host = (parsed.hostname or "").casefold()
    if not host:
        raise CatalogError("catalog_untrusted_endpoint")
    path = parsed.path.rstrip("/")
    return f"https://{host}{path}"


def split_model_id(model_id: Any) -> tuple[str, str] | None:
    """Split ``provider/model`` on the first slash; None when malformed."""
    if not isinstance(model_id, str) or "/" not in model_id:
        return None
    provider, model = model_id.split("/", 1)
    provider = provider.strip()
    model = model.strip()
    if not provider or not model or any(ch.isspace() for ch in provider):
        return None
    return provider, model


def is_opencode_verified_free(model_id: Any, policy: Mapping[str, Any] | None) -> bool:
    """Replicate the legacy OpenCode free-model policy (fail-closed)."""
    parsed = split_model_id(model_id)
    if parsed is None:
        return False
    provider, model = parsed
    if provider.casefold() != OPENCODE_PROVIDER:
        return False
    free_models = policy.get("free_models") if isinstance(policy, Mapping) else None
    if isinstance(free_models, list):
        entries = {
            item.strip().casefold()
            for item in free_models
            if isinstance(item, str)
            and "/" in item
            and item.split("/", 1)[0].strip()
            and item.split("/", 1)[1].strip()
        }
        return str(model_id).strip().casefold() in entries
    return model.casefold().endswith("-free")


def _coerce_coefficient(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _first_present(mapping: Mapping[str, Any], names: tuple[str, ...]) -> Any:
    for name in names:
        if name in mapping:
            return mapping[name]
    return None


def _normalize_entry(raw: Any, key: str | None = None) -> AnyModelEntry:
    if not isinstance(raw, Mapping):
        raise CatalogError("catalog_malformed")
    raw_id = raw.get("id", key)
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise CatalogError("catalog_malformed")
    model_id = raw_id.strip()
    if model_id.startswith(ANYMODEL_PROVIDER + "/"):
        model_id = model_id.split("/", 1)[1].strip()
    if not model_id or any(ch.isspace() for ch in model_id):
        raise CatalogError("catalog_malformed")

    active_raw = raw.get("active")
    if isinstance(active_raw, bool):
        active = active_raw
    else:
        status = raw.get("status")
        if status == "active":
            active = True
        elif status in {"inactive", "disabled", "deprecated"}:
            active = False
        else:
            raise CatalogError("catalog_malformed")

    billing = raw.get("billing")
    pricing = raw.get("pricing")
    unit = _first_present(raw, ("billing_unit", "unit"))
    if unit is None and isinstance(billing, Mapping):
        unit = billing.get("unit")
    if unit is None and isinstance(pricing, Mapping):
        unit = pricing.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        raise CatalogError("catalog_malformed")
    unit = unit.strip()
    if unit not in VALID_BILLING_UNITS:
        raise CatalogError("billing_unit_invalid")

    def coefficient(*names: str) -> Any:
        direct = _first_present(raw, names)
        if direct is not None:
            return direct
        for container in (pricing, billing):
            if isinstance(container, Mapping):
                nested = _first_present(container, names)
                if nested is not None:
                    return nested
        return None

    input_coefficient = _coerce_coefficient(
        coefficient("input_coefficient", "input", "prompt")
    )
    output_coefficient = _coerce_coefficient(
        coefficient("output_coefficient", "output", "completion")
    )
    return AnyModelEntry(
        model_id=model_id,
        active=active,
        billing_unit=unit,
        input_coefficient=input_coefficient,
        output_coefficient=output_coefficient,
    )


def validate_anymodel_catalog(
    raw: Any,
    *,
    now: datetime | None = None,
    trusted_endpoint: str = ANYMODEL_TRUSTED_ENDPOINT,
    max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
) -> AnyModelCatalog:
    """Validate a raw AnyModel catalog; raise :class:`CatalogError` on failure."""
    if not isinstance(raw, Mapping):
        raise CatalogError("catalog_malformed")
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds <= 0:
        raise CatalogError("catalog_malformed")

    source = _first_present(
        raw, ("source_endpoint", "source", "endpoint", "base_url")
    )
    if source is None:
        raise CatalogError("catalog_untrusted_endpoint")
    normalized_source = normalize_endpoint(source)
    normalized_trusted = normalize_endpoint(trusted_endpoint)
    if normalized_source != normalized_trusted:
        raise CatalogError("catalog_untrusted_endpoint")

    fetched_raw = _first_present(raw, ("fetched_at", "generated_at", "updated_at"))
    fetched_at = _parse_timestamp(fetched_raw)
    current = _as_utc(now)
    age = (current - fetched_at).total_seconds()
    if age > max_age_seconds or age < -MAX_FUTURE_SKEW_SECONDS:
        raise CatalogError("catalog_stale")

    models_raw = raw.get("models")
    entries: dict[str, AnyModelEntry] = {}
    if isinstance(models_raw, Mapping):
        iterator = list(models_raw.items())
        for key, value in iterator:
            if not isinstance(key, str):
                raise CatalogError("catalog_malformed")
            entry = _normalize_entry(value, key=key)
            if entry.model_id in entries:
                raise CatalogError("catalog_malformed")
            entries[entry.model_id] = entry
    elif isinstance(models_raw, list):
        for value in models_raw:
            entry = _normalize_entry(value)
            if entry.model_id in entries:
                raise CatalogError("catalog_malformed")
            entries[entry.model_id] = entry
    else:
        raise CatalogError("catalog_malformed")

    if not entries:
        raise CatalogError("catalog_malformed")

    return AnyModelCatalog(
        source_endpoint=normalized_source,
        fetched_at=fetched_at,
        entries=MappingProxyType(entries),
    )


def _deny(
    reason: str,
    *,
    provider: str | None = None,
    model_id: str | None = None,
    pricing_status: str | None = None,
    catalog: AnyModelCatalog | None = None,
    entry: AnyModelEntry | None = None,
) -> AdmissionDecision:
    return AdmissionDecision(
        allowed=False,
        reason=reason,
        provider=provider,
        model_id=model_id,
        pricing_status=pricing_status or reason,
        catalog_fetched_at=(
            catalog.fetched_at.isoformat() if catalog is not None else None
        ),
        billing_unit=entry.billing_unit if entry is not None else None,
        input_coefficient=entry.input_coefficient if entry is not None else None,
        output_coefficient=entry.output_coefficient if entry is not None else None,
    )


def _normalize_verified_models(value: Any) -> frozenset[str]:
    """Normalize an inference-verified allow-list; unknown shapes => empty."""
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple, set, frozenset)):
        return frozenset()
    normalized: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        text = item.strip()
        if text.startswith(ANYMODEL_PROVIDER + "/"):
            text = text.split("/", 1)[1].strip()
        if text:
            normalized.add(text)
    return frozenset(normalized)


def evaluate_anymodel_admission(
    model_id: Any,
    *,
    catalog: AnyModelCatalog | None,
    catalog_error: str | None = None,
    active_models: Any = None,
    inference_verified_models: Any = None,
    now: datetime | None = None,
    max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
) -> AdmissionDecision:
    """Evaluate an AnyModel model against runtime, catalog, verification, price."""
    parsed = split_model_id(model_id)
    if parsed is None:
        return _deny("denied_invalid_model_id")
    provider, model = parsed
    if provider.casefold() != ANYMODEL_PROVIDER:
        return _deny(
            "denied_provider_mismatch", provider=provider, model_id=model
        )
    if model.casefold() in ANYMODEL_ROUTER_ALIASES:
        return _deny(
            "denied_anymodel_router_forbidden",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
        )

    if catalog is None:
        reason = "denied_anymodel_" + (catalog_error or "catalog_missing")
        return _deny(reason, provider=ANYMODEL_PROVIDER, model_id=model)

    if not catalog.is_fresh(now=now, max_age_seconds=max_age_seconds):
        return _deny(
            "denied_anymodel_catalog_stale",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
        )

    if active_models is not None:
        active = set(active_models) if not isinstance(active_models, str) else {active_models}
        if str(model_id).strip() not in active:
            return _deny(
                "denied_anymodel_runtime_unknown",
                provider=ANYMODEL_PROVIDER,
                model_id=model,
                catalog=catalog,
            )

    entry = catalog.entries.get(model)
    if entry is None:
        return _deny(
            "denied_anymodel_model_unknown",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
        )
    if not entry.active:
        return _deny(
            "denied_anymodel_model_inactive",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
            entry=entry,
        )
    verified = _normalize_verified_models(inference_verified_models)
    if model not in verified:
        return _deny(
            "denied_anymodel_inference_unverified",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
            entry=entry,
        )
    if entry.billing_unit not in VALID_BILLING_UNITS:
        return _deny(
            "denied_anymodel_billing_unit_invalid",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
            entry=entry,
        )
    if entry.input_coefficient is None or entry.output_coefficient is None:
        return _deny(
            "denied_anymodel_price_unknown",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
            entry=entry,
        )
    if entry.input_coefficient != 0 or entry.output_coefficient != 0:
        return _deny(
            "denied_anymodel_price_nonzero",
            provider=ANYMODEL_PROVIDER,
            model_id=model,
            catalog=catalog,
            entry=entry,
        )
    return AdmissionDecision(
        allowed=True,
        reason="anymodel_verified_zero_price",
        provider=ANYMODEL_PROVIDER,
        model_id=model,
        pricing_status="verified_zero_price",
        catalog_fetched_at=catalog.fetched_at.isoformat(),
        billing_unit=entry.billing_unit,
        input_coefficient=entry.input_coefficient,
        output_coefficient=entry.output_coefficient,
    )


def evaluate_admission(
    model_id: Any,
    *,
    policy: Mapping[str, Any] | None,
    active_models: Any = None,
    catalog: AnyModelCatalog | None = None,
    catalog_error: str | None = None,
    inference_verified_models: Any = None,
    now: datetime | None = None,
    max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
) -> AdmissionDecision:
    """Provider-aware admission gate used by plan, validate and invocation."""
    parsed = split_model_id(model_id)
    if parsed is None:
        return _deny("denied_invalid_model_id")
    provider, model = parsed
    provider_cf = provider.casefold()
    if provider_cf == OPENCODE_PROVIDER:
        if not is_opencode_verified_free(model_id, policy):
            return _deny(
                "denied_opencode_not_verified_free",
                provider=OPENCODE_PROVIDER,
                model_id=model,
            )
        if active_models is not None:
            active = set(active_models) if not isinstance(active_models, str) else {active_models}
            if str(model_id).strip() not in active:
                return _deny(
                    "denied_opencode_runtime_unknown",
                    provider=OPENCODE_PROVIDER,
                    model_id=model,
                )
        return AdmissionDecision(
            allowed=True,
            reason="opencode_verified_free",
            provider=OPENCODE_PROVIDER,
            model_id=model,
            pricing_status="verified_free",
        )
    if provider_cf == ANYMODEL_PROVIDER:
        if inference_verified_models is None:
            settings = anymodel_policy_settings(policy)
            inference_verified_models = settings["inference_verified_models"]
        return evaluate_anymodel_admission(
            model_id,
            catalog=catalog,
            catalog_error=catalog_error,
            active_models=active_models,
            inference_verified_models=inference_verified_models,
            now=now,
            max_age_seconds=max_age_seconds,
        )
    return _deny(
        "denied_unknown_provider", provider=provider, model_id=model
    )


def admitted_free_candidates(
    candidates: Any,
    *,
    policy: Mapping[str, Any] | None,
    active_models: Any = None,
    catalog: AnyModelCatalog | None = None,
    catalog_error: str | None = None,
    now: datetime | None = None,
    max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
) -> list[str]:
    """Return candidates admitted as free and active, in original order.

    This is the single canonical admission gate shared by ``model_selection``,
    the Telegram ``router`` and the OpenCode ``dispatcher``. It delegates every
    decision to :func:`evaluate_admission`, so unknown providers, unknown
    prices, paid models and inactive models are all denied consistently.

    ``candidates`` must be an iterable of ``provider/model`` strings. Non-string
    entries are skipped. The result preserves the input order and contains only
    admitted model IDs.
    """
    if not isinstance(candidates, (list, tuple)):
        return []
    admitted: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        decision = evaluate_admission(
            candidate,
            policy=policy,
            active_models=active_models,
            catalog=catalog,
            catalog_error=catalog_error,
            now=now,
            max_age_seconds=max_age_seconds,
        )
        if decision.allowed:
            admitted.append(candidate)
    return admitted


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AnyModelCatalogClient:
    """Fetch the AnyModel catalog from the trusted endpoint.

    The API key is read from ``ANYMODEL_API_KEY`` in the process environment
    (or an explicitly injected environment mapping for tests). The key is never
    included in ``repr`` or raised error text.
    """

    def __init__(
        self,
        *,
        base_url: str = ANYMODEL_TRUSTED_ENDPOINT,
        env: Mapping[str, str] | None = None,
        transport: Callable[..., tuple[int, bytes]] | None = None,
        timeout: float = 10.0,
        max_response_bytes: int = 1_000_000,
    ) -> None:
        self.base_url = normalize_endpoint(base_url)
        self._env = env
        self._transport = transport
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be positive")
        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int) or max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        self._timeout = float(timeout)
        self._max_response_bytes = max_response_bytes

    def __repr__(self) -> str:
        mode = "custom" if self._transport is not None else "urllib"
        return (
            f"AnyModelCatalogClient(base_url={self.base_url!r}, "
            f"transport={mode!r}, timeout={self._timeout!r})"
        )

    def _api_key(self) -> str:
        env = self._env if self._env is not None else os.environ
        value = env.get(ANYMODEL_API_KEY_ENV) if isinstance(env, Mapping) else None
        if not isinstance(value, str) or not value.strip():
            raise CatalogError("api_key_missing")
        return value.strip()

    def fetch_raw(self) -> Any:
        key = self._api_key()
        url = self.base_url.rstrip("/") + "/models"
        headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}

        if self._transport is not None:
            try:
                result = self._transport("GET", url, headers, None, self._timeout)
            except CatalogError:
                raise
            except Exception:
                raise CatalogError("network_error") from None
        else:
            request = urllib.request.Request(url, headers=headers, method="GET")
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}),
                _NoRedirect(),
            )
            try:
                with opener.open(request, timeout=self._timeout) as response:
                    status = getattr(response, "getcode", lambda: 200)() or 200
                    raw = response.read(self._max_response_bytes + 1)
                result = (status, raw)
            except urllib.error.HTTPError as exc:
                # Preserve the HTTP status and a safe body keyword category.
                status_code = int(getattr(exc, "code", 0) or 0)
                try:
                    body = exc.read(self._max_response_bytes)
                except Exception:
                    body = b""
                body_text = _decode_bounded(body, max_bytes=self._max_response_bytes)
                reason, details = _classify_http_response(status_code, body_text)
                raise CatalogError(reason, details=details) from None
            except (urllib.error.URLError, TimeoutError, OSError):
                raise CatalogError("network_error") from None
            except Exception:
                raise CatalogError("network_error") from None

        if not isinstance(result, (tuple, list)) or len(result) != 2:
            raise CatalogError("network_error")
        status, raw = result
        if isinstance(status, bool) or not isinstance(status, int):
            raise CatalogError("catalog_malformed")
        if status != 200:
            reason, details = _classify_http_response(
                int(status),
                _decode_bounded(raw, max_bytes=self._max_response_bytes),
            )
            raise CatalogError(reason, details=details)
        if isinstance(raw, bytearray):
            raw = bytes(raw)
        elif isinstance(raw, str):
            raw = raw.encode("utf-8")
        elif not isinstance(raw, bytes):
            raise CatalogError("catalog_malformed")
        if len(raw) > self._max_response_bytes:
            raise CatalogError("catalog_malformed")
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise CatalogError("catalog_malformed") from None

    def fetch(
        self,
        *,
        now: datetime | None = None,
        max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
    ) -> AnyModelCatalog:
        return validate_anymodel_catalog(
            self.fetch_raw(),
            now=now,
            trusted_endpoint=self.base_url,
            max_age_seconds=max_age_seconds,
        )


def load_anymodel_catalog_file(
    path: str | os.PathLike[str],
    *,
    now: datetime | None = None,
    trusted_endpoint: str = ANYMODEL_TRUSTED_ENDPOINT,
    max_age_seconds: int = DEFAULT_MAX_CATALOG_AGE_SECONDS,
) -> AnyModelCatalog:
    """Load a cached catalog from disk and validate source/freshness/schema."""
    try:
        with open(path, "r", encoding="utf-8") as stream:
            raw = json.load(stream)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise CatalogError("catalog_unavailable") from None
    return validate_anymodel_catalog(
        raw,
        now=now,
        trusted_endpoint=trusted_endpoint,
        max_age_seconds=max_age_seconds,
    )


def anymodel_policy_settings(policy: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return safe AnyModel settings from the routing policy (no secrets)."""
    defaults = {
        "trusted_endpoint": ANYMODEL_TRUSTED_ENDPOINT,
        "max_catalog_age_seconds": DEFAULT_MAX_CATALOG_AGE_SECONDS,
        "billing_unit": None,
        "api_key_env": ANYMODEL_API_KEY_ENV,
        "inference_verified_models": (),
    }
    if not isinstance(policy, Mapping):
        return defaults
    section = policy.get("provider_policy")
    if not isinstance(section, Mapping):
        return defaults
    anymodel = section.get("anymodel")
    if not isinstance(anymodel, Mapping):
        return defaults
    settings = dict(defaults)
    endpoint = anymodel.get("trusted_endpoint")
    if isinstance(endpoint, str) and endpoint.strip():
        try:
            settings["trusted_endpoint"] = normalize_endpoint(endpoint)
        except CatalogError:
            pass
    max_age = anymodel.get("max_catalog_age_seconds")
    if isinstance(max_age, int) and not isinstance(max_age, bool) and max_age > 0:
        settings["max_catalog_age_seconds"] = max_age
    billing_unit = anymodel.get("billing_unit")
    if isinstance(billing_unit, str) and billing_unit.strip():
        settings["billing_unit"] = billing_unit.strip()
    api_key_env = anymodel.get("api_key_env")
    if isinstance(api_key_env, str) and api_key_env.strip():
        settings["api_key_env"] = api_key_env.strip()
    verified = _normalize_verified_models(
        anymodel.get("inference_verified_models")
    )
    settings["inference_verified_models"] = verified
    return settings


def safe_model_diagnostics(
    policy: Mapping[str, Any] | None,
    *,
    active_models: Any = None,
    catalog: AnyModelCatalog | None = None,
    catalog_error: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build secret-free per-role model admission diagnostics."""
    settings = anymodel_policy_settings(policy)
    catalog_info: dict[str, Any] = {
        "status": "ok" if catalog is not None else "unavailable",
        "reason": catalog_error,
        "reason_label": catalog_error_label(catalog_error),
        "source_endpoint": (
            catalog.source_endpoint if catalog is not None else settings["trusted_endpoint"]
        ),
        "fetched_at": (
            catalog.fetched_at.isoformat() if catalog is not None else None
        ),
        "fresh": (
            catalog.is_fresh(
                now=now, max_age_seconds=settings["max_catalog_age_seconds"]
            )
            if catalog is not None
            else False
        ),
        "entry_count": len(catalog.entries) if catalog is not None else 0,
    }
    roles_out: dict[str, list[dict[str, Any]]] = {}
    role_candidates = policy.get("role_candidates") if isinstance(policy, Mapping) else None
    if not isinstance(role_candidates, Mapping):
        role_candidates = {}
    for role, candidates in role_candidates.items():
        if not isinstance(role, str) or not isinstance(candidates, list):
            continue
        entries_out: list[dict[str, Any]] = []
        for candidate in candidates:
            if not isinstance(candidate, str):
                continue
            decision = evaluate_admission(
                candidate,
                policy=policy,
                active_models=active_models,
                catalog=catalog,
                catalog_error=catalog_error,
                now=now,
                max_age_seconds=settings["max_catalog_age_seconds"],
            )
            entries_out.append({
                "model": candidate,
                "provider": decision.provider,
                "model_id": decision.model_id,
                "admitted": decision.allowed,
                "reason": decision.reason,
                "pricing_status": decision.pricing_status,
                "billing_unit": decision.billing_unit,
                "input_coefficient": decision.input_coefficient,
                "output_coefficient": decision.output_coefficient,
            })
        roles_out[role] = entries_out
    return {
        "provider_policy": {
            "allowed_providers": sorted(ALLOWED_PROVIDERS),
            "paid_models_enabled": bool(
                policy.get("paid_models_enabled", False)
                if isinstance(policy, Mapping)
                else False
            ),
            "automatic_paid_fallback": bool(
                policy.get("automatic_paid_fallback", False)
                if isinstance(policy, Mapping)
                else False
            ),
            "anymodel": {
                "trusted_endpoint": settings["trusted_endpoint"],
                "max_catalog_age_seconds": settings["max_catalog_age_seconds"],
                "api_key_env": settings["api_key_env"],
                "api_key_configured": bool(
                    (os.environ.get(settings["api_key_env"]) or "").strip()
                ),
                "inference_verified_models": sorted(
                    settings["inference_verified_models"]
                ),
            },
        },
        "catalog": catalog_info,
        "roles": roles_out,
    }
