#!/usr/bin/env python3
"""Safely merge the reviewed UAT autonomous agent profiles into OpenCode config."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_CONFIG = Path.home() / ".config" / "opencode" / "opencode.json"
DEFAULT_PROFILE = Path(__file__).resolve().parents[1] / "integrations" / "opencode" / "autonomous-worker-agent.jsonc.example"


def read_profile(path: Path) -> dict[str, Any]:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines()
             if not line.lstrip().startswith("//")]
    profile = json.loads("\n".join(lines))
    agents = profile.get("agent") if isinstance(profile, dict) else None
    if not isinstance(agents, dict) or not agents:
        raise ValueError("profile must contain an agent object")
    for name, agent in agents.items():
        if not isinstance(agent, dict):
            raise ValueError(f"invalid agent profile: {name}")
        model = agent.get("model", "")
        permission = agent.get("permission", {})
        if not (isinstance(model, str) and model.startswith("opencode/") and model.endswith("-free")):
            raise ValueError(f"agent {name} is not pinned to an OpenCode FREE model")
        if permission.get("question") != "deny":
            raise ValueError(f"agent {name} must deny interactive questions")
        if permission.get("bash", {}).get("*") != "deny":
            raise ValueError(f"agent {name} must deny unlisted shell commands")
        if permission.get("external_directory", {}).get("*") != "deny":
            raise ValueError(f"agent {name} must deny external directories")
    return profile


def merge_config(config: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("OpenCode config root must be an object")
    existing_agents = config.get("agent", {})
    if not isinstance(existing_agents, dict):
        raise ValueError("OpenCode agent config must be an object")
    additions = profile["agent"]
    conflicts = sorted(set(existing_agents).intersection(additions))
    if conflicts:
        raise ValueError("refusing to overwrite existing agents: " + ", ".join(conflicts))
    merged = dict(config)
    merged["agent"] = {**existing_agents, **additions}
    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--apply", action="store_true", help="write config after backup; default is dry-run")
    args = parser.parse_args()
    try:
        profile = read_profile(args.profile)
        config_path = args.config.expanduser()
        if config_path.is_symlink() or not config_path.is_file():
            raise ValueError("OpenCode config must be an existing regular file, not a symlink")
        current = json.loads(config_path.read_text(encoding="utf-8"))
        merged = merge_config(current, profile)
        print("PROFILE VALIDATED")
        print("AGENTS: " + ", ".join(sorted(profile["agent"])))
        if not args.apply:
            print("MODE: dry-run (no files changed)")
            return 0
        mode = stat.S_IMODE(config_path.stat().st_mode)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup = config_path.with_name(config_path.name + ".backup-uat-autonomous-" + stamp)
        shutil.copy2(config_path, backup)
        fd, temporary_name = tempfile.mkstemp(prefix=config_path.name + ".", suffix=".tmp", dir=config_path.parent)
        try:
            os.fchmod(fd, mode)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(merged, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, config_path)
        except Exception:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise
        print("MODE: applied")
        print("BACKUP: " + str(backup))
        return 0
    except Exception as exc:
        print(f"HOLD: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
