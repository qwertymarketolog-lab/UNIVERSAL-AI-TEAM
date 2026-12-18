#!/usr/bin/env python3
"""Bounded local worker for durable Telegram tasks.

The worker is opt-in. It claims QUEUED tasks from the existing Telegram SQLite
store, uses a renewable lease to prevent duplicate execution, and invokes one
explicit FREE OpenCode model in an allowlisted non-main Git worktree.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB = "/root/.local/state/universal-ai-team/tasks.sqlite3"
DEFAULT_MODEL = "opencode/deepseek-v4.1-flash-free"
TERMINAL = {"DONE", "FAILED", "BLOCKED", "HOLD", "CANCELLED"}


def redact(text: str) -> str:
    """Remove common credential forms before task results/errors are persisted."""
    value = re.sub(
        r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password|authorization)\s*[:=]\s*([^\s,;]+)",
        r"\1=[REDACTED]", text,
    )
    value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", value)
    value = re.sub(r"\b(?:ghp_|github_pat_|sk-)[A-Za-z0-9_]{12,}\b", "[REDACTED_TOKEN]", value)
    return value


def classify_agent_result(output: str) -> tuple[str, str | None]:
    """Accept success only when the agent returns the required explicit status line."""
    first = next((line.strip() for line in output.splitlines() if line.strip()), "")
    if not first.startswith("STATUS: "):
        return "HOLD", "agent result is missing the required STATUS line"
    value = first.removeprefix("STATUS: ").strip()
    mapping = {
        "DONE": ("DONE", None),
        "FAILED": ("FAILED", "agent reported FAILED"),
        "BLOCKED": ("BLOCKED", "agent reported BLOCKED"),
        "HOLD": ("HOLD", "agent reported HOLD"),
        "BLOCKED_QUOTA": ("HOLD", "agent reported BLOCKED_QUOTA; no paid fallback attempted"),
        "CANCELLED": ("CANCELLED", "agent reported CANCELLED"),
    }
    return mapping.get(value, ("HOLD", "agent returned an unknown task status"))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def parse_roots(value: str) -> tuple[Path, ...]:
    roots = tuple(Path(item).expanduser().resolve() for item in value.split(os.pathsep) if item)
    if not roots:
        raise ValueError("UAT_WORKER_ALLOWED_ROOTS must contain at least one path")
    return roots


def validate_workspace(project_dir: str, roots: tuple[Path, ...]) -> Path:
    raw = Path(project_dir).expanduser()
    if not raw.is_absolute():
        raise ValueError("task workspace must be an absolute path")
    root = raw.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("task workspace is not a directory")
    if not any(root == allowed or allowed in root.parents for allowed in roots):
        raise ValueError("task workspace is outside UAT_WORKER_ALLOWED_ROOTS")
    git = root / ".git"
    if not (git.is_dir() or git.is_file()):
        raise ValueError("task workspace is not a Git worktree")
    branch = subprocess.run(
        ["git", "-C", str(root), "branch", "--show-current"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.strip()
    if not branch or branch in {"main", "master"}:
        raise ValueError("worker refuses detached, main, or master worktrees")
    return root


def authorize_project_for_worker(project_dir: str, registry_dir: str | Path,
                                  worktree_root: str | Path, model: str) -> dict[str, Any]:
    """Require a verified, explicit per-project standing worker grant."""
    project_root = Path(project_dir).expanduser().resolve(strict=True)
    registry_root = Path(registry_dir).expanduser().resolve(strict=True)
    configured_worktree_root = Path(worktree_root).expanduser().resolve(strict=True)
    if not registry_root.is_dir():
        raise ValueError("worker project registry is unavailable")
    matches: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for record_path in sorted(registry_root.glob("*.json")):
        if record_path.is_symlink() or not record_path.is_file():
            raise ValueError("worker registry entries must be regular files")
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("worker registry contains an unreadable record") from exc
        local = record.get("local", {}) if isinstance(record, dict) else {}
        worktrees = local.get("worktrees", []) if isinstance(local, dict) else []
        if not isinstance(worktrees, list):
            raise ValueError("worker registry worktree list is invalid")
        for item in worktrees:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                continue
            try:
                registered_root = Path(item["path"]).expanduser().resolve(strict=True)
            except OSError:
                continue
            if registered_root == project_root:
                matches.append((record, item))
    if len(matches) != 1:
        raise ValueError("project path is not uniquely registered for worker execution")
    record, worktree = matches[0]
    verification = record.get("verification", {})
    if record.get("status") != "active_verified" or verification.get("status") != "verified":
        raise ValueError("project registry verification is not active and verified")
    if worktree.get("state") != "verified":
        raise ValueError("registered source worktree is not verified")
    access = record.get("access")
    if not isinstance(access, dict) or access.get("execution_enabled") is not False:
        raise ValueError("Host Adapter execution flag must remain disabled")
    grant = record.get("worker_access")
    if not isinstance(grant, dict) or grant.get("enabled") is not True:
        raise ValueError("project has no explicit worker_access grant")
    if Path(grant.get("worktree_root", "")).expanduser().resolve() != configured_worktree_root:
        raise ValueError("configured task worktree root does not match project authorization")
    allowed_branches = grant.get("allowed_branches")
    branch = subprocess.run(
        ["git", "-C", str(project_root), "branch", "--show-current"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.strip()
    if not isinstance(allowed_branches, list) or branch not in allowed_branches:
        raise ValueError("source branch is not authorized for autonomous work")
    if model not in grant.get("allowed_models", []):
        raise ValueError("FREE model is not authorized by the project registry")
    # Current OpenCode profile grants whole-worktree editing. Narrow path grants
    # are rejected until they can be enforced in the runtime permission map.
    if grant.get("allowed_paths") not in (["**"], ["*"]):
        raise ValueError("worker currently requires an explicit whole-worktree path grant")
    for flag in (
        "allow_network", "allow_install", "allow_system", "allow_git_publish",
        "allow_commit", "allow_paid_fallback", "allow_secret_access",
        "allow_shell_unlisted", "allow_external_directories",
    ):
        if grant.get(flag) is not False:
            raise ValueError(f"worker grant must explicitly deny {flag}")
    return {"project_id": record.get("project_id"), "branch": branch}


def prepare_task_worktree(project_dir: str, task_id: str,
                          roots: tuple[Path, ...], worktree_root: str | Path) -> Path:
    """Create or resume an isolated non-main worktree for one durable task."""
    if not re.fullmatch(r"uat-[a-f0-9]{12}", task_id):
        raise ValueError("task ID is not a valid UAT task identifier")
    source = Path(project_dir).expanduser().resolve(strict=True)
    if not any(source == allowed or allowed in source.parents for allowed in roots):
        raise ValueError("source repository is outside UAT_WORKER_ALLOWED_ROOTS")
    if not source.is_dir():
        raise ValueError("source repository is not a directory")
    top = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "--show-toplevel"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.strip()
    if Path(top).resolve() != source:
        raise ValueError("task project path must be the Git repository root")
    base_branch = subprocess.run(
        ["git", "-C", str(source), "branch", "--show-current"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.strip()
    if not base_branch:
        raise ValueError("source repository is in detached HEAD state")

    destination_root = Path(worktree_root).expanduser().resolve(strict=True)
    if not destination_root.is_dir():
        raise ValueError("task worktree root is not a directory")
    if not any(destination_root == allowed or allowed in destination_root.parents for allowed in roots):
        raise ValueError("task worktree root is outside UAT_WORKER_ALLOWED_ROOTS")
    target = destination_root / task_id
    expected_branch = "uat-task/" + task_id

    if target.is_symlink():
        raise ValueError("task worktree path must not be a symlink")
    if target.exists():
        workspace = validate_workspace(str(target), roots)
        actual_branch = subprocess.run(
            ["git", "-C", str(workspace), "branch", "--show-current"],
            check=True, capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        if actual_branch != expected_branch:
            raise ValueError("existing task worktree has an unexpected branch")
        return workspace

    dirty = subprocess.run(
        ["git", "-C", str(source), "status", "--porcelain"],
        check=True, capture_output=True, text=True, timeout=5,
    ).stdout.strip()
    if dirty:
        raise ValueError("source repository has local changes; refusing to create task worktree")
    subprocess.run(
        ["git", "-C", str(source), "worktree", "add", "-b", expected_branch,
         str(target), "HEAD"],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return validate_workspace(str(target), roots)


class WorkerStore:
    """Atomic SQLite task claims and renewable leases over the existing task DB."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        if not self.path.is_file():
            raise FileNotFoundError("task database does not exist; start Telegram task intake first")
        self._initialize()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    def _initialize(self) -> None:
        with self.connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS worker_leases (
                    task_id TEXT PRIMARY KEY,
                    worker_id TEXT NOT NULL,
                    lease_expires_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS worker_heartbeats (
                    worker_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    current_task_id TEXT,
                    last_heartbeat TEXT NOT NULL
                )
            """)

    def heartbeat(self, worker_id: str, status: str, task_id: str | None = None, lease_seconds: int = 90) -> None:
        now = iso(utcnow())
        with self.connect() as conn:
            conn.execute("""
                INSERT INTO worker_heartbeats(worker_id,status,current_task_id,last_heartbeat)
                VALUES(?,?,?,?)
                ON CONFLICT(worker_id) DO UPDATE SET
                    status=excluded.status,
                    current_task_id=excluded.current_task_id,
                    last_heartbeat=excluded.last_heartbeat
            """, (worker_id, status, task_id, now))
            if task_id:
                cursor = conn.execute("""
                    UPDATE worker_leases SET lease_expires_at=?,updated_at=?
                    WHERE task_id=? AND worker_id=?
                """, (iso(utcnow() + timedelta(seconds=lease_seconds)), now, task_id, worker_id))
                if cursor.rowcount != 1:
                    raise RuntimeError("worker lease was lost during heartbeat")

    def claim(self, worker_id: str, lease_seconds: int, max_attempts: int) -> dict[str, Any] | None:
        now_dt = utcnow()
        now = iso(now_dt)
        expires = iso(now_dt + timedelta(seconds=lease_seconds))
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("""
                SELECT t.*, l.worker_id AS lease_owner, l.lease_expires_at,
                       COALESCE(l.attempts,0) AS attempts
                FROM tasks t LEFT JOIN worker_leases l ON l.task_id=t.task_id
                WHERE t.status='QUEUED'
                   OR (t.status='RUNNING' AND (l.lease_expires_at IS NULL OR l.lease_expires_at <= ?))
                ORDER BY t.created_at ASC LIMIT 25
            """, (now,)).fetchall()
            for row in rows:
                if int(row["attempts"]) >= max_attempts:
                    conn.execute(
                        "UPDATE tasks SET status='HOLD',error=?,updated_at=? WHERE task_id=?",
                        ("worker retry budget exhausted", now, row["task_id"]),
                    )
                    continue
                cur = conn.execute("""
                    INSERT INTO worker_leases(task_id,worker_id,lease_expires_at,attempts,updated_at)
                    VALUES(?,?,?,?,?)
                    ON CONFLICT(task_id) DO UPDATE SET
                        worker_id=excluded.worker_id,
                        lease_expires_at=excluded.lease_expires_at,
                        attempts=worker_leases.attempts+1,
                        updated_at=excluded.updated_at
                    WHERE worker_leases.lease_expires_at <= ?
                """, (row["task_id"], worker_id, expires, int(row["attempts"])+1, now, now))
                if cur.rowcount != 1:
                    continue
                conn.execute(
                    "UPDATE tasks SET status='RUNNING',error=NULL,updated_at=? WHERE task_id=?",
                    (now, row["task_id"]),
                )
                claimed = conn.execute(
                    "SELECT * FROM tasks WHERE task_id=?", (row["task_id"],)
                ).fetchone()
                return dict(claimed)
        return None

    def task_status(self, task_id: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT status FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return row["status"] if row else None

    def finish(self, task_id: str, worker_id: str, status: str,
               response: str | None = None, error: str | None = None) -> None:
        if status not in TERMINAL:
            raise ValueError("invalid terminal status")
        now = iso(utcnow())
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            lease = conn.execute(
                "SELECT worker_id FROM worker_leases WHERE task_id=?", (task_id,)
            ).fetchone()
            if lease is None or lease["worker_id"] != worker_id:
                raise RuntimeError("worker lease was lost; refusing to finalize task")
            cursor = conn.execute("""
                UPDATE tasks SET status=?,response=?,error=?,updated_at=?
                WHERE task_id=? AND status IN ('RUNNING','CANCEL_REQUESTED')
            """, (status, redact(response) if response else None,
                  redact(error) if error else None, now, task_id))
            if cursor.rowcount != 1:
                raise RuntimeError("task state changed before finalization")
            conn.execute("DELETE FROM worker_leases WHERE task_id=?", (task_id,))

    def retry_or_hold(self, task_id: str, worker_id: str, max_attempts: int, error: str) -> None:
        now = iso(utcnow())
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            lease = conn.execute(
                "SELECT worker_id,attempts FROM worker_leases WHERE task_id=?", (task_id,)
            ).fetchone()
            if lease is None or lease["worker_id"] != worker_id:
                raise RuntimeError("worker lease was lost; refusing to change task state")
            status = "QUEUED" if int(lease["attempts"]) < max_attempts else "HOLD"
            conn.execute(
                "UPDATE tasks SET status=?,error=?,updated_at=? WHERE task_id=? AND status='RUNNING'",
                (status, error[:1000], now, task_id),
            )
            conn.execute("DELETE FROM worker_leases WHERE task_id=?", (task_id,))


class TaskCancelled(RuntimeError):
    """Raised when an owner cancellation is observed during execution."""


class OpenCodeRunner:
    """Non-interactive CLI invocation pinned to one explicitly FREE model."""

    def __init__(self, model: str, agent: str, timeout: int):
        if not model.startswith("opencode/") or not model.endswith("-free"):
            raise ValueError("worker accepts only an explicit OpenCode FREE model ID")
        if agent != "uat-autonomous-lead":
            raise ValueError("worker may invoke only the reviewed uat-autonomous-lead profile")
        self.model, self.agent, self.timeout = model, agent, timeout

    @staticmethod
    def _stop_process(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        except ProcessLookupError:
            return
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            process.communicate()

    def run(self, task: dict[str, Any], workspace: Path, heartbeat: Any, cancelled: Any) -> str:
        prompt = (
            "Выполни задачу в этом Git worktree автономно и доведи её до проверяемого "
            "результата. Работай только внутри текущего проекта и его выделенной ветки. "
            "Не запрашивай подтверждение для обычного чтения, редактирования файлов "
            "проекта, тестов и сборки, если эти операции разрешены конфигурацией агента. "
            "Не обращайся к платным моделям и не переключай провайдера. Не устанавливай "
            "зависимости, не меняй системные настройки, не трогай секреты, не делай "
            "commit/push/merge/deploy. При блокировке или нехватке квоты остановись "
            "и верни точный статус. Сохрани тестовые доказательства и перечисли изменения. Первая строка ответа должна быть строго одной из: STATUS: DONE, STATUS: FAILED, STATUS: BLOCKED, STATUS: HOLD, STATUS: BLOCKED_QUOTA.\n\n"
            f"TASK_ID: {task['task_id']}\n"
            f"OWNER_REQUEST:\n{task['prompt']}"
        )
        command = [
            "opencode", "run", "--agent", self.agent, "--model", self.model,
            prompt,
        ]
        process = subprocess.Popen(
            command, cwd=workspace, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=(os.name == "posix"),
        )
        deadline = time.monotonic() + self.timeout
        stdout = stderr = ""
        while True:
            try:
                stdout, stderr = process.communicate(timeout=5)
                break
            except subprocess.TimeoutExpired:
                try:
                    heartbeat()
                except Exception:
                    self._stop_process(process)
                    raise
                if cancelled():
                    self._stop_process(process)
                    raise TaskCancelled("owner requested cancellation")
                if time.monotonic() >= deadline:
                    self._stop_process(process)
                    raise subprocess.TimeoutExpired(command, self.timeout)
        output = (stdout or "").strip()
        if process.returncode != 0:
            detail = redact((stderr or output or "OpenCode exited unsuccessfully").strip())
            raise RuntimeError(f"OpenCode exit={process.returncode}: {detail[:1200]}")
        if not output:
            raise RuntimeError("OpenCode returned an empty result")
        return redact(output[-12000:])



class Worker:
    def __init__(self, store: WorkerStore, runner: OpenCodeRunner,
                 roots: tuple[Path, ...], worktree_root: Path, registry_dir: Path,
                 worker_id: str, poll_seconds: int, lease_seconds: int, max_attempts: int):
        self.store, self.runner, self.roots = store, runner, roots
        self.worktree_root = worktree_root
        self.registry_dir = registry_dir
        self.worker_id = worker_id
        self.poll_seconds, self.lease_seconds = poll_seconds, lease_seconds
        self.max_attempts = max_attempts
        self.stop_requested = False

    def stop(self, *_: Any) -> None:
        self.stop_requested = True

    def run(self, once: bool = False) -> None:
        while not self.stop_requested:
            self.store.heartbeat(self.worker_id, "IDLE")
            task = self.store.claim(self.worker_id, self.lease_seconds, self.max_attempts)
            if task is None:
                if once:
                    return
                time.sleep(self.poll_seconds)
                continue
            self.store.heartbeat(self.worker_id, "RUNNING", task["task_id"], self.lease_seconds)
            try:
                if self.store.task_status(task["task_id"]) == "CANCEL_REQUESTED":
                    self.store.finish(task["task_id"], self.worker_id, "CANCELLED")
                    continue
                authorize_project_for_worker(
                    task["project_dir"], self.registry_dir, self.worktree_root, self.runner.model
                )
                workspace = prepare_task_worktree(
                    task["project_dir"], task["task_id"], self.roots, self.worktree_root
                )
                result = self.runner.run(
                    task, workspace,
                    heartbeat=lambda: self.store.heartbeat(
                        self.worker_id, "RUNNING", task["task_id"], self.lease_seconds
                    ),
                    cancelled=lambda: self.store.task_status(task["task_id"]) == "CANCEL_REQUESTED",
                )
                if self.store.task_status(task["task_id"]) == "CANCEL_REQUESTED":
                    self.store.finish(task["task_id"], self.worker_id, "CANCELLED")
                else:
                    branch_name = subprocess.run(
                        ["git", "-C", str(workspace), "branch", "--show-current"],
                        check=True, capture_output=True, text=True, timeout=5,
                    ).stdout.strip()
                    report = f"WORKTREE: {workspace}\nBRANCH: {branch_name}\n\n{result}"
                    result_status, result_error = classify_agent_result(result)
                    self.store.finish(
                        task["task_id"], self.worker_id, result_status,
                        response=report, error=result_error,
                    )
            except subprocess.TimeoutExpired:
                self.store.retry_or_hold(
                    task["task_id"], self.worker_id, self.max_attempts,
                    "OpenCode execution timed out",
                )
            except Exception as exc:
                self.store.retry_or_hold(
                    task["task_id"], self.worker_id, self.max_attempts,
                    redact(f"{type(exc).__name__}: {exc}"),
                )
            finally:
                self.store.heartbeat(self.worker_id, "IDLE")
            if once:
                return


def main() -> int:
    parser = argparse.ArgumentParser(description="Bounded UAT local task worker")
    parser.add_argument("--once", action="store_true", help="claim at most one task, then exit")
    args = parser.parse_args()
    if os.environ.get("UAT_WORKER_EXECUTION_ENABLED") != "true":
        print("HOLD: set UAT_WORKER_EXECUTION_ENABLED=true only after reviewing the runbook")
        return 2
    try:
        db = os.environ.get("TASK_DB_PATH", DEFAULT_DB)
        roots = parse_roots(os.environ.get("UAT_WORKER_ALLOWED_ROOTS", ""))
        worktree_root = Path(os.environ.get(
            "UAT_WORKER_WORKTREE_ROOT",
            str(Path.home() / ".local/share/universal-ai-team/worktrees"),
        )).expanduser().resolve()
        registry_dir = Path(os.environ.get(
            "UAT_WORKER_REGISTRY_DIR",
            str(Path(__file__).resolve().parents[2] / "registry" / "projects"),
        )).expanduser().resolve()
        worker_id = os.environ.get("UAT_WORKER_ID", f"worker-{uuid.uuid4().hex[:12]}")
        model = os.environ.get("UAT_WORKER_MODEL", DEFAULT_MODEL)
        agent = os.environ.get("UAT_WORKER_AGENT", "uat-autonomous-lead")
        timeout = int(os.environ.get("UAT_WORKER_TIMEOUT_SECONDS", "1800"))
        poll = int(os.environ.get("UAT_WORKER_POLL_SECONDS", "5"))
        lease = int(os.environ.get("UAT_WORKER_LEASE_SECONDS", "90"))
        retries = int(os.environ.get("UAT_WORKER_MAX_ATTEMPTS", "2"))
        if not 30 <= lease <= 3600 or not 1 <= retries <= 5 or not 1 <= poll <= 60:
            raise ValueError("worker timing/retry configuration is outside safe bounds")
        if not 30 <= timeout <= 7200:
            raise ValueError("UAT_WORKER_TIMEOUT_SECONDS must be between 30 and 7200")
        worker = Worker(
            WorkerStore(db), OpenCodeRunner(model, agent, timeout),
            roots, worktree_root, registry_dir, worker_id, poll, lease, retries,
        )
        signal.signal(signal.SIGTERM, worker.stop)
        signal.signal(signal.SIGINT, worker.stop)
        worker.run(once=args.once)
        return 0
    except Exception as exc:
        print(f"HOLD: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
