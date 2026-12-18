"""Sleepytoken → UAT CLI bridge (single execution path via the UAT Dispatcher).

This module is the missing CLI entrypoint referenced by ``integrations/model_hub/
ACTIVATION.md`` (`python3 -m integrations.opencode.sleepytoken_bridge ...`). It
wires the Sleepytoken native CLI (raised as a "custom agent") into the existing
``SleepytokenAdapter``, which in turn uses ONLY the existing ``OpenCodeDispatcher``.

Security contract (fail-closed):
- The bridge NEVER calls AnyModel/Beget/OpenCode HTTP endpoints itself. It builds
  an ``OpenCodeDispatcher`` and delegates to ``SleepytokenAdapter``; every task
  is planned/admitted and dispatched through the single Dispatcher + the single
  ``provider_policy`` admission gate.
- It never reads or prints secrets. OpenCode Basic credentials come only from
  ``OpenCodeClient``'s own env-file loader (default ``~/.config/opencode/server.env``),
  and are never serialized.
- Paid providers require the explicit ``--authorize-paid`` flag (default off) and
  are further gated by ``provider_policy`` / ``team_switch``; automatic paid
  fallback is never performed.
- ``--plan-only`` builds a plan without creating any session.

Exit codes: 0 = completed/held-safely, 2 = usage/validation error, 3 = blocked.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

try:  # Package-style: python -m integrations.opencode.sleepytoken_bridge
    from .sleepytoken_adapter import (
        SleepytokenAdapter,
        TaskStore,
        ValidationError,
    )
    from .dispatcher import OpenCodeClient, OpenCodeDispatcher, ConfigurationError
except ImportError:  # Flat fallback for tests with integrations/opencode on sys.path
    try:
        from sleepytoken_adapter import (  # type: ignore
            SleepytokenAdapter,
            TaskStore,
            ValidationError,
        )
        from dispatcher import OpenCodeClient, OpenCodeDispatcher, ConfigurationError  # type: ignore
    except Exception:  # pragma: no cover - only when package layout is missing
        raise


DEFAULT_PROVIDER = "UAT-OPENCODE"
DEFAULT_PROJECT_DIR = "/root/UNIVERSAL-AI-TEAM-INTEGRATION"
DEFAULT_TASK_DB = "/root/.local/state/universal-ai-team/sleepytoken-tasks.sqlite3"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sleepytoken_bridge",
        description="Sleepytoken -> UAT Dispatcher bridge (single execution path).",
    )
    parser.add_argument("prompt", nargs="?", default=None,
                        help="Task prompt (data from Sleepytoken).")
    parser.add_argument("--yes", action="store_true",
                        help="Non-interactive mode (accepted for CLI compatibility).")
    parser.add_argument("--provider", default=DEFAULT_PROVIDER,
                        help="Provider profile: UAT-OPENCODE | UAT-ANYMODEL | UAT-BEGET "
                             "(aliases: UAT-FREE-5 / UAT-BEGET-6).")
    parser.add_argument("--project-dir", default=DEFAULT_PROJECT_DIR,
                        help="Absolute project directory (execution boundary).")
    parser.add_argument("--task-db", default=DEFAULT_TASK_DB,
                        help="SQLite task-store path for history/resume.")
    parser.add_argument("--idempotency-key", default=None,
                        help="Optional idempotency key.")
    parser.add_argument("--plan-only", action="store_true",
                        help="Build a plan only; do not dispatch/experiment sessions.")
    parser.add_argument("--authorize-paid", action="store_true",
                        help="Explicit paid execution authorization (default off).")
    parser.add_argument("--base-url", default="http://127.0.0.1:4096",
                        help="Loopback OpenCode API base URL.")
    return parser


def _resolve_project_dir(raw: Any) -> str:
    if isinstance(raw, Path):
        path = raw
    elif not isinstance(raw, str) or not raw.strip():
        raise ValidationError("project dir is required")
    else:
        path = Path(raw.strip())
    try:
        resolved = path.expanduser().resolve(strict=True)
    except (OSError, ValueError, RuntimeError):
        raise ValidationError(f"project dir not accessible: {raw!r}") from None
    if not resolved.is_dir() or not resolved.is_absolute():
        raise ValidationError(f"project dir must be an absolute directory: {raw!r}")
    return str(resolved)


def build_dispatcher(base_url: str) -> OpenCodeDispatcher:
    """Build the real local OpenCode dispatcher (loopback only)."""
    try:
        client = OpenCodeClient(base_url=base_url)
    except ConfigurationError as exc:
        raise ConfigurationError("cannot build OpenCodeClient: " + str(exc)) from None
    return OpenCodeDispatcher(client)


def run(
    dispatcher: OpenCodeDispatcher,
    *,
    prompt: str,
    provider: str = DEFAULT_PROVIDER,
    project_dir: str = DEFAULT_PROJECT_DIR,
    task_db: str = DEFAULT_TASK_DB,
    idempotency_key: str | None = None,
    plan_only: bool = False,
    authorize_paid: bool = False,
    quota: Any = None,
) -> dict[str, Any]:
    """Execute one Sleepytoken task through the existing Dispatcher only.

    ``quota`` is an optional ``{provider -> QuotaRecord}`` mapping. It is
    injected for wired quota sources and tests; the CLI does NOT fabricate an
    AVAILABLE quota (UNKNOWN quota stays fail-closed).
    """
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValidationError("prompt is required")
    directory = _resolve_project_dir(project_dir)

    if plan_only:
        plan = dispatcher.plan(
            task_id="st-plan-",
            prompt=prompt,
            directory=directory,
            allowed_directories=[directory],
        )
        return {"mode": "plan_only", "plan": plan}

    store = TaskStore(task_db)
    adapter = SleepytokenAdapter(
        dispatcher,
        store=store,
        allowed_directories=[directory],
    )
    if isinstance(quota, dict):
        for provider, record in quota.items():
            adapter.set_quota(provider, record)
    try:
        record = adapter.accept_task(
            prompt=prompt,
            project_dir=directory,
            provider=provider,
            idempotency_key=idempotency_key,
        )
        out = adapter.run_task(record["task_id"], authorize_paid=authorize_paid)
        out["mode"] = "dispatch"
        return out
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    prompt = args.prompt
    if prompt is None:
        # Sleepytoken injects the prompt as the {prompt} placeholder; if it is
        # empty, refuse rather than invent a task.
        print(json.dumps({"error": "prompt is required", "exit": 2},
                         ensure_ascii=False))
        return 2

    try:
        if not args.plan_only:
            dispatcher = build_dispatcher(args.base_url)
        else:
            dispatcher = build_dispatcher(args.base_url)  # still loopback client
        result = run(
            dispatcher,
            prompt=prompt,
            provider=args.provider,
            project_dir=args.project_dir,
            task_db=args.task_db,
            idempotency_key=args.idempotency_key,
            plan_only=args.plan_only,
            authorize_paid=args.authorize_paid,
        )
    except (ValidationError, ConfigurationError) as exc:
        print(json.dumps({"error": str(exc), "exit": 2}, ensure_ascii=False))
        return 2
    except Exception as exc:  # noqa: BLE001 - bounded safe capture
        message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
        safe = str(message)[:500]
        print(json.dumps({"error": safe, "blocked": True, "exit": 3},
                         ensure_ascii=False))
        return 3

    print(json.dumps(result, ensure_ascii=False, default=str))
    if result.get("blocked"):
        return 3
    return 0


if __name__ == "__main__":  # pragma: no cover - entrypoint only
    raise SystemExit(main())
