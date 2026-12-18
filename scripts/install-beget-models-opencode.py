#!/usr/bin/env python3
"""Safely expose the complete external UAT catalog in OpenCode via Model Hub.

The canonical 46-model roster includes 11 native OpenCode models, 32 Beget
models and 3 AnyModel models. Native OpenCode models remain on OpenCode; all
35 external models are exposed through the UAT Model Hub provider. Dry-run by
default. This does not enable paid inference or verify price/availability.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "registry" / "catalog-seed.json"
DEFAULT_CONFIG = Path.home() / ".config" / "opencode" / "opencode.json"
PROVIDER_ID = "uatmodelhub"
BASE_URL = "http://127.0.0.1:8787/v1"


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read valid JSON from {path}: {type(exc).__name__}") from None
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def build_models(seed: dict[str, Any]) -> dict[str, dict[str, str]]:
    rows = seed.get("models")
    if not isinstance(rows, list) or not rows:
        raise ValueError("catalog seed has no models array")
    result: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    providers = {"opencode", "beget", "anymodel"}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("catalog contains a non-object model entry")
        provider = row.get("provider")
        model_id = row.get("model_id")
        if provider not in providers:
            raise ValueError(f"unsupported provider in catalog: {provider!r}")
        if not isinstance(model_id, str) or not model_id.strip() or model_id.strip() != model_id:
            raise ValueError(f"invalid model ID in catalog: {model_id!r}")
        full_id = f"{provider}/{model_id}"
        if full_id in seen:
            raise ValueError(f"duplicate model ID in catalog: {full_id}")
        seen.add(full_id)
        # Native OpenCode models are provided by OpenCode itself. Only external
        # adapters belong in the UAT Model Hub provider namespace.
        if provider == "opencode":
            continue
        label = "Beget" if provider == "beget" else "AnyModel"
        result[full_id] = {"name": f"{label} · {model_id}"}
    if len(seen) != 46 or sum(1 for x in seen if x.startswith("opencode/")) != 11:
        raise ValueError(f"catalog roster mismatch: expected 46 total (11 native OpenCode), found {len(seen)}")
    if len(result) != 35:
        raise ValueError(f"expected 35 external models for UAT Model Hub, found {len(result)}")
    return result


def merge(config: dict[str, Any], models: dict[str, dict[str, str]]) -> tuple[dict[str, Any], list[str]]:
    updated = json.loads(json.dumps(config))
    providers = updated.setdefault("provider", {})
    if not isinstance(providers, dict):
        raise ValueError("OpenCode config 'provider' must be an object")
    provider = providers.get(PROVIDER_ID)
    if provider is None:
        provider = {
            "npm": "@ai-sdk/openai-compatible",
            "name": "UAT Model Hub",
            "options": {
                "baseURL": BASE_URL,
                "apiKey": "{env:UAT_MODEL_HUB_TOKEN}",
            },
            "models": {},
        }
        providers[PROVIDER_ID] = provider
    if not isinstance(provider, dict):
        raise ValueError("provider.uatmodelhub must be an object")
    if provider.get("npm") not in (None, "@ai-sdk/openai-compatible"):
        raise ValueError("provider.uatmodelhub uses a different npm adapter; refusing to overwrite")
    options = provider.setdefault("options", {})
    if not isinstance(options, dict):
        raise ValueError("provider.uatmodelhub.options must be an object")
    if options.get("baseURL") not in (None, BASE_URL):
        raise ValueError("provider.uatmodelhub has a different baseURL; refusing to overwrite")
    # Preserve an existing credential reference (for example a user-managed
    # env var name). Never print, replace, or serialize it outside the config.
    # Only supply the documented default when no apiKey is configured.
    provider.setdefault("npm", "@ai-sdk/openai-compatible")
    provider.setdefault("name", "UAT Model Hub")
    options.setdefault("baseURL", BASE_URL)
    options.setdefault("apiKey", "{env:UAT_MODEL_HUB_TOKEN}")
    target = provider.setdefault("models", {})
    if not isinstance(target, dict):
        raise ValueError("provider.uatmodelhub.models must be an object")
    added: list[str] = []
    for model_id, definition in models.items():
        existing = target.get(model_id)
        if existing is None:
            target[model_id] = definition
            added.append(model_id)
        elif not isinstance(existing, dict):
            raise ValueError(f"existing model entry {model_id} is not an object")
        # Preserve user-customized model definitions; never overwrite them.
    return updated, added


def atomic_write(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + ".backup-beget-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, backup)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        # Validate the exact bytes before replacing the live config.
        json.loads(Path(temp_name).read_text(encoding="utf-8"))
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return backup


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--apply", action="store_true", help="write changes; default is dry-run")
    args = parser.parse_args()
    try:
        seed = load_json(SEED)
        config = load_json(args.config)
        models = build_models(seed)
        updated, added = merge(config, models)
        already = len(models) - len(added)
        print(f"DECLARED EXTERNAL MODELS: {len(models)} (32 Beget + 3 AnyModel)")
        print(f"ALREADY PRESENT: {already}")
        print(f"TO ADD: {len(added)}")
        for model_id in added:
            print(f"  + uatmodelhub/{model_id}")
        if not args.apply:
            print("DRY-RUN: no files changed; rerun with --apply")
            return 0
        backup = atomic_write(args.config, updated)
        print(f"APPLIED: {args.config}")
        print(f"BACKUP: {backup}")
        print("PAID INFERENCE: unchanged; this installer does not enable it")
        return 0
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
