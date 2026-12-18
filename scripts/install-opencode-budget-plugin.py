#!/usr/bin/env python3
"""Install the UAT session-budget OpenCode plugin (dry-run by default)."""
from __future__ import annotations

import argparse
import os
import shutil
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "integrations" / "opencode" / "plugins" / "uat-budget-context.ts"
DEFAULT_TARGET = Path.home() / ".config" / "opencode" / "plugins" / "uat-budget-context.ts"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    parser.add_argument("--apply", action="store_true", help="install plugin; default is dry-run")
    args = parser.parse_args()
    target = args.target.expanduser()
    try:
        if not SOURCE.is_file() or SOURCE.is_symlink():
            raise ValueError("repository plugin source is missing or unsafe")
        content = SOURCE.read_bytes()
        if target.exists():
            if target.is_symlink() or not target.is_file():
                raise ValueError("plugin target exists and is not a regular file")
            if target.read_bytes() == content:
                print("STATUS: already installed with exact repository content")
                return 0
            raise ValueError("refusing to overwrite an existing different plugin")
        print("SOURCE: " + str(SOURCE))
        print("TARGET: " + str(target))
        if not args.apply:
            print("MODE: dry-run (no files changed)")
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_name, 0o644)
            os.replace(temp_name, target)
        except Exception:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
            raise
        print("APPLIED: yes")
        print("PLUGIN: uat-budget-context")
        return 0
    except Exception as exc:
        print(f"HOLD: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
