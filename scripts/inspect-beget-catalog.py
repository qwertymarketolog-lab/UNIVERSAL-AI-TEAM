#!/usr/bin/env python3
"""Inspect the live Beget AI Gateway model catalog without exposing credentials.

Reads BEGET_AI_API_KEY from the environment, calls GET /v1/models, and prints
only model identifiers, availability-like fields, and pricing-related fields.
It never prints request headers, the API key, or raw response bodies.
"""
from __future__ import annotations

import json
import os
import shlex
import sys
import urllib.error
import urllib.request
from typing import Any

ENDPOINT = "https://api-llm.beget.com/v1/models"
MAX_RESPONSE_BYTES = 5_000_000
PRICE_WORDS = ("price", "pricing", "cost", "rate", "billing", "prompt", "completion", "input", "output")
ID_KEYS = ("id", "model", "model_id", "name")
STATUS_KEYS = ("status", "active", "available", "enabled")


def safe_model_id(row: dict[str, Any]) -> str | None:
    for key in ID_KEYS:
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def pricing_fields(value: Any, path: str = "", depth: int = 0) -> dict[str, Any]:
    found: dict[str, Any] = {}
    if depth > 5:
        return found
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            child_path = f"{path}.{key_text}" if path else key_text
            if isinstance(child, (int, float)) and not isinstance(child, bool):
                if any(word in child_path.casefold() for word in PRICE_WORDS):
                    found[child_path] = child
            elif isinstance(child, (dict, list)):
                found.update(pricing_fields(child, child_path, depth + 1))
    elif isinstance(value, list):
        for index, child in enumerate(value[:1000]):
            found.update(pricing_fields(child, f"{path}[{index}]", depth + 1))
    return found


def safe_pricing_value(value: Any, depth: int = 0) -> Any:
    """Preserve the provider's nested pricing schema without exposing other row fields."""
    if depth > 6:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:256]
    if isinstance(value, dict):
        return {
            str(key)[:100]: safe_pricing_value(child, depth + 1)
            for key, child in list(value.items())[:100]
        }
    if isinstance(value, list):
        return [safe_pricing_value(child, depth + 1) for child in value[:100]]
    return f"<unsupported:{type(value).__name__}>"


def load_env_file() -> None:
    configured = (
        os.environ.get("UAT_MODEL_HUB_ENV_FILE")
        or os.environ.get("OPENCODE_ENV_FILE")
        or "/root/.config/opencode/server.env"
    )
    try:
        lines = open(configured, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if not name or not (name[0].isalpha() or name[0] == "_"):
            continue
        if not all(ch.isalnum() or ch == "_" for ch in name) or name in os.environ:
            continue
        try:
            parts = shlex.split(value, comments=True, posix=True)
        except ValueError:
            continue
        os.environ[name] = " ".join(parts)


def main() -> int:
    load_env_file()
    key = os.environ.get("BEGET_AI_API_KEY", "").strip()
    if not key:
        print("ERROR: BEGET_AI_API_KEY is not set (key value is never requested or printed).", file=sys.stderr)
        return 2
    request = urllib.request.Request(
        ENDPOINT,
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        print(f"ERROR: Beget catalog HTTP {exc.code}; response body suppressed.", file=sys.stderr)
        return 3
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"ERROR: Beget catalog request failed: {type(exc).__name__}.", file=sys.stderr)
        return 4
    if len(raw) > MAX_RESPONSE_BYTES:
        print("ERROR: catalog response exceeds safety size limit.", file=sys.stderr)
        return 5
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("ERROR: Beget returned non-JSON or malformed catalog; body suppressed.", file=sys.stderr)
        return 6
    rows = payload.get("data") if isinstance(payload, dict) else None
    if rows is None and isinstance(payload, dict):
        rows = payload.get("models")
    if not isinstance(rows, list):
        keys = sorted(str(k) for k in payload.keys()) if isinstance(payload, dict) else []
        print(json.dumps({"http_status": status, "top_level_keys": keys, "catalog_shape": "unrecognized"}, ensure_ascii=False, indent=2))
        return 7
    output = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        item: dict[str, Any] = {"id": safe_model_id(row)}
        item["status_fields"] = {k: row[k] for k in STATUS_KEYS if k in row and isinstance(row[k], (str, int, float, bool))}
        item["field_names"] = sorted(str(k) for k in row.keys())
        item["pricing_object"] = safe_pricing_value(row.get("pricing")) if "pricing" in row else None
        item["pricing_fields"] = pricing_fields(row.get("pricing", {}), "pricing")
        output.append(item)
    print(json.dumps({
        "http_status": status,
        "endpoint": ENDPOINT,
        "model_count": len(output),
        "models": output,
        "note": "Only model IDs, status fields, field names and bounded pricing metadata are shown; no inference request was sent."
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
