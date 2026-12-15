#!/usr/bin/env python3
"""Read-only Beget AI Gateway model discovery and routing-candidate reconciliation.

This module calls only GET /v1/models. It never invokes chat or embedding inference,
never writes OpenCode configuration, and never enables a model for execution.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API_URL = "https://api-llm.beget.com/v1/models"
API_HOST = "api-llm.beget.com"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 10


class CatalogError(RuntimeError):
    """Safe, user-displayable catalog discovery error."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Do not forward a bearer token through an HTTP redirect."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def _api_key(value: str | None) -> str:
    key = value if value is not None else os.environ.get("BEGET_API_KEY", "")
    if not isinstance(key, str) or not key.strip():
        raise CatalogError("BEGET_API_KEY is not configured")
    if any(ch in key for ch in ("\\r", "\\n")):
        raise CatalogError("BEGET_API_KEY contains invalid characters")
    return key.strip()


def _normalize_models(payload: Any) -> list[dict[str, str | int | None]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise CatalogError("Beget catalog response has an unexpected schema")
    if not payload["data"]:
        raise CatalogError("Beget catalog response contains no models")

    models: list[dict[str, str | int | None]] = []
    seen: set[str] = set()
    for item in payload["data"]:
        if not isinstance(item, dict):
            raise CatalogError("Beget catalog contains a malformed model entry")
        model_id = item.get("id")
        if (not isinstance(model_id, str) or not model_id or
                model_id != model_id.strip() or len(model_id) > 256 or
                any(ord(ch) < 32 for ch in model_id)):
            raise CatalogError("Beget catalog contains an invalid model ID")
        if model_id in seen:
            raise CatalogError("Beget catalog contains duplicate model IDs")
        seen.add(model_id)
        record: dict[str, str | int | None] = {"id": model_id}
        for field in ("object", "owned_by"):
            value = item.get(field)
            if isinstance(value, str) and len(value) <= 256:
                record[field] = value
        created = item.get("created")
        if isinstance(created, int) and not isinstance(created, bool) and created >= 0:
            record["created"] = created
        models.append(record)
    return models


def fetch_catalog(api_key: str | None = None, *, timeout: int = DEFAULT_TIMEOUT_SECONDS,
                 opener: Any = None) -> list[dict[str, str | int | None]]:
    """Fetch exact provider model IDs using a bounded, read-only HTTPS GET."""
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 30:
        raise CatalogError("timeout must be an integer between 1 and 30 seconds")
    key = _api_key(api_key)
    request = urllib.request.Request(
        API_URL,
        headers={
            "Authorization": "Bearer " + key,
            "Accept": "application/json",
            "User-Agent": "UNIVERSAL-AI-TEAM-model-catalog/1.0",
        },
        method="GET",
    )
    client = opener or urllib.request.build_opener(_NoRedirectHandler())
    try:
        with client.open(request, timeout=timeout) as response:
            final_url = response.geturl() if hasattr(response, "geturl") else API_URL
            parsed = urllib.parse.urlparse(final_url)
            if parsed.scheme != "https" or parsed.hostname != API_HOST:
                raise CatalogError("Beget catalog returned an unexpected response URL")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise CatalogError(f"Beget catalog request failed with HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise CatalogError(f"Beget catalog network request failed ({type(exc.reason).__name__})") from None
    except CatalogError:
        raise
    except Exception as exc:
        raise CatalogError(f"Beget catalog request failed ({type(exc).__name__})") from None

    if len(raw) > MAX_RESPONSE_BYTES:
        raise CatalogError("Beget catalog response exceeds the 2 MiB safety limit")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise CatalogError("Beget catalog response is not valid UTF-8 JSON") from None
    return _normalize_models(payload)


def reconcile_candidates(models: list[dict[str, str | int | None]],
                         routing_config: Any) -> dict[str, Any]:
    """Compare discovered IDs with configured beget/* candidates; never enable them."""
    if not isinstance(routing_config, dict):
        raise CatalogError("Routing config must be a JSON object")
    roles = routing_config.get("role_candidates")
    if not isinstance(roles, dict):
        raise CatalogError("Routing config has no valid role_candidates object")

    discovered = {item["id"] for item in models}
    candidates: dict[str, list[str]] = {}
    for role, values in roles.items():
        if not isinstance(role, str) or not isinstance(values, list):
            raise CatalogError("Routing config contains malformed role candidates")
        for candidate in values:
            if not isinstance(candidate, str):
                raise CatalogError("Routing config contains a non-string model candidate")
            if candidate.startswith("beget/"):
                provider_id = candidate[len("beget/"): ]
                if not provider_id or provider_id != provider_id.strip():
                    raise CatalogError("Routing config contains an invalid Beget candidate")
                candidates.setdefault(candidate, []).append(role)

    matched = []
    unmatched = []
    for candidate, assigned_roles in sorted(candidates.items()):
        provider_id = candidate[len("beget/"): ]
        entry = {"configured_candidate": candidate, "provider_model_id": provider_id,
                 "roles": sorted(set(assigned_roles))}
        (matched if provider_id in discovered else unmatched).append(entry)
    configured_ids = {item["provider_model_id"] for item in matched + unmatched}
    unassigned = sorted(discovered - configured_ids)
    return {
        "matched_candidates": matched,
        "unmatched_candidates": unmatched,
        "discovered_unassigned_model_ids": unassigned,
        "execution_enabled": False,
        "paid_models_enabled": False,
        "automatic_paid_fallback": False,
    }


def build_snapshot(models: list[dict[str, str | int | None]],
                   routing_config: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "source": API_URL,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "discovered_model_count": len(models),
        "models": models,
        "reconciliation": reconcile_candidates(models, routing_config),
        "notes": [
            "Exact provider IDs are preserved; display names are not used to derive IDs.",
            "Catalog presence does not prove inference, tool-calling, or role suitability.",
            "No prices are inferred from this endpoint.",
            "This snapshot does not change routing configuration or authorize paid calls.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Beget model catalog discovery")
    parser.add_argument("--routing-config", default="config/model-routing.json",
                        help="Path to the existing routing policy JSON")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)
    try:
        config = json.loads(Path(args.routing_config).read_text(encoding="utf-8"))
        models = fetch_catalog(timeout=args.timeout)
        snapshot = build_snapshot(models, config)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"catalog sync blocked: {type(exc).__name__}", file=sys.stderr)
        return 2
    except CatalogError as exc:
        print(f"catalog sync blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
