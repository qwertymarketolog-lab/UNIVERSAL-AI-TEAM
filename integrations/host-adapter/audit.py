"""Append-only metadata audit log for Host Adapter requests."""
from __future__ import annotations
import json
import os
import stat
import time
from pathlib import Path
from typing import Any

def audit_event(event: str, *, project_id: str | None = None, operation: str,
                outcome: str, request_id: str | None = None,
                path: str | None = None, audit_file: Path | str | None = None) -> None:
    target = Path(audit_file or os.environ.get("ADAPTER_AUDIT_FILE", "/var/lib/universal-ai-team/audit/adapter.jsonl"))
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    record: dict[str, Any] = {"timestamp": int(time.time()), "event": event,
        "project_id": project_id, "operation": operation, "outcome": outcome,
        "request_id": request_id}
    if path is not None:
        record["path"] = path
    raw = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Audit target is not a regular file")
        os.write(fd, raw)
    finally:
        os.close(fd)
