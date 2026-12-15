"""Bounded metadata-only inventory for the owner's home directory.

No file contents are opened. Symlinks and sensitive locations are never followed.
"""
from __future__ import annotations
import os
import stat
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path("/root")
MAX_ENTRIES = 50000
MAX_DEPTH = 6
MAX_RESULTS = 40
EXCLUDED_DIRS = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".config", "keyrings", "secrets", "credentials", "__pycache__"}
SENSITIVE_NAMES = (".env", "secret", "credential", "token", "password", "private_key", "id_rsa", "id_ed25519", "known_hosts", "authorized_keys")

def _sensitive(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in SENSITIVE_NAMES)

def inventory_root(root: Path = ROOT) -> dict[str, Any]:
    """Return bounded directory/file metadata only; never read file bytes."""
    root = root.resolve(strict=True)
    if root != Path("/root"):
        raise ValueError("PC audit root is fixed to /root")
    totals: dict[str, dict[str, int]] = {}
    extensions: Counter[str] = Counter()
    repos: list[str] = []
    errors = entries = 0
    truncated = False

    def visit(directory: Path, depth: int, bucket: str) -> None:
        nonlocal errors, entries, truncated
        if depth > MAX_DEPTH or entries >= MAX_ENTRIES:
            truncated = True
            return
        try:
            iterator = os.scandir(directory)
        except (PermissionError, OSError):
            errors += 1
            return
        with iterator:
            for item in iterator:
                if entries >= MAX_ENTRIES:
                    truncated = True
                    return
                name = item.name
                if _sensitive(name):
                    continue
                try:
                    mode = item.stat(follow_symlinks=False).st_mode
                    entries += 1
                    if stat.S_ISLNK(mode):
                        continue
                    if stat.S_ISDIR(mode):
                        if name in EXCLUDED_DIRS:
                            continue
                        if name == ".git":
                            repos.append(str(Path(item.path).parent.relative_to(root)))
                            continue
                        if depth == 0:
                            child_bucket = name
                            totals.setdefault(child_bucket, {"bytes": 0, "files": 0, "dirs": 0})
                        else:
                            child_bucket = bucket
                        if bucket in totals:
                            totals[bucket]["dirs"] += 1
                        visit(Path(item.path), depth + 1, child_bucket)
                    elif stat.S_ISREG(mode):
                        size = item.stat(follow_symlinks=False).st_size
                        if bucket:
                            totals.setdefault(bucket, {"bytes": 0, "files": 0, "dirs": 0})
                            totals[bucket]["bytes"] += size
                            totals[bucket]["files"] += 1
                        suffix = Path(name).suffix.lower()
                        if suffix and len(suffix) <= 12:
                            extensions[suffix] += 1
                except (PermissionError, OSError):
                    errors += 1

    visit(root, 0, "")
    largest = sorted(({"directory": name, **values} for name, values in totals.items()), key=lambda row: row["bytes"], reverse=True)[:MAX_RESULTS]
    complete = errors == 0 and not truncated
    return {
        "status": "VERIFIED_METADATA_ONLY" if complete else "INCOMPLETE_METADATA",
        "root": "/root",
        "entries_examined": entries, "directories": largest,
        "git_repositories": sorted(set(repos))[:MAX_RESULTS],
        "file_extensions": dict(extensions.most_common(20)),
        "permission_errors": errors, "truncated": truncated,
        "contents_read": False, "symlinks_followed": False,
        "excluded_sensitive_locations": True,
        "note": "Metadata inventory only; no cleanup or file-content inspection performed.",
    }
