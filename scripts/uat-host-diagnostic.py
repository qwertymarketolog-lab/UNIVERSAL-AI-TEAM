#!/usr/bin/env python3
"""One-shot read-only UAT host diagnostic. Never reads secret file contents or process environments."""
from __future__ import annotations

import argparse
import json
import os
import socket
import stat
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_CONFIGS = (
    "/root/.config/opencode/opencode.json",
    "/root/.config/opencode/server.env",
    "/root/.config/rusturisto/adapter.env",
    "/root/.config/rusturisto/telegram.env",
)
PORTS = {"opencode": 4096, "host_adapter": 8765, "model_hub": 8787}
SERVICES = (
    "universal-ai-team-adapter.service",
    "rusturisto-telegram-bot.service",
    "uat-model-hub.service",
    "opencode.service",
)


def command(args: list[str], timeout: int = 5) -> dict[str, Any]:
    try:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=timeout, check=False,
        )
        return {
            "exit_code": result.returncode,
            "stdout": result.stdout.strip()[:2000],
            "stderr": result.stderr.strip()[:500],
        }
    except FileNotFoundError:
        return {"error": "command_not_found"}
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except Exception as exc:
        return {"error": type(exc).__name__}


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def safe_file_metadata(path: str) -> dict[str, Any]:
    target = Path(path)
    try:
        info = target.stat()
        return {
            "exists": True,
            "regular_file": stat.S_ISREG(info.st_mode),
            "mode": oct(stat.S_IMODE(info.st_mode)),
            "size_bytes": info.st_size,
        }
    except FileNotFoundError:
        return {"exists": False}
    except OSError as exc:
        return {"error": type(exc).__name__}


def process_inventory() -> list[dict[str, Any]]:
    result = command(["ps", "-eo", "pid=,comm="])
    if result.get("exit_code") != 0:
        return []
    keywords = ("opencode", "telegram", "universal-ai-team", "model_hub", "adapter")
    found = []
    for line in result.get("stdout", "").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        pid, comm = parts
        if any(word in comm.lower() for word in keywords):
            found.append({"pid": pid, "command": comm})
    return found[:50]


def git_inventory(repo: str) -> dict[str, Any]:
    path = Path(repo).expanduser()
    if not path.is_dir():
        return {"available": False}
    branch = command(["git", "-C", str(path), "branch", "--show-current"])
    head = command(["git", "-C", str(path), "rev-parse", "--short", "HEAD"])
    status = command(["git", "-C", str(path), "status", "--short"])
    return {
        "available": branch.get("exit_code") == 0 and head.get("exit_code") == 0,
        "branch": branch.get("stdout", ""),
        "head": head.get("stdout", ""),
        "working_tree": status.get("stdout", "")[:1000],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.getcwd(), help="repository path; no files are modified")
    args = parser.parse_args()
    report = {
        "diagnostic": "UAT read-only host inventory",
        "read_only": True,
        "opencode_version": command(["opencode", "--version"]),
        "ports": {name: {"port": port, "listening": port_open(port)} for name, port in PORTS.items()},
        "services": {
            name: command(["systemctl", "is-active", name])
            for name in SERVICES
        },
        "processes": process_inventory(),
        "config_file_metadata_only": {
            path: safe_file_metadata(path) for path in DEFAULT_CONFIGS
        },
        "repository": git_inventory(args.repo),
        "safety": {
            "secret_contents_read": False,
            "process_environment_read": False,
            "network_requests_made": False,
            "files_modified": False,
            "services_changed": False,
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
