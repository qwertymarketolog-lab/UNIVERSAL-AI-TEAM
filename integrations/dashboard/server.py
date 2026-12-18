"""Read-only loopback Dashboard for UNIVERSAL-AI-TEAM UAT.

Stdlib-only. Exposes GET/HEAD endpoints that read local registry records,
SQLite task history and model-routing configuration strictly read-only.
No project, model or runtime action is executed and no data is mutated.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import socket
import sqlite3
import stat
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable, Mapping

COMPONENT_NAME = "universal-ai-team-dashboard"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "registry" / "projects"
DEFAULT_ROUTING_PATH = REPO_ROOT / "config" / "model-routing.json"
DEFAULT_TASK_DB_PATH = Path(
    "/root/.local/state/universal-ai-team/tasks.sqlite3"
)

DEFAULT_TASK_LIMIT = 20
MIN_TASK_LIMIT = 1
MAX_TASK_LIMIT = 100

PRODUCTION_EXECUTION_DISABLED = "PRODUCTION EXECUTION DISABLED"
RUNTIME_VERIFICATION_UNKNOWN = "UNKNOWN"

CSP_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; "
    "base-uri 'none'; frame-ancestors 'none'"
)
SECURITY_HEADERS = (
    ("Content-Security-Policy", CSP_POLICY),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
    ("X-Frame-Options", "DENY"),
)

MAX_CONFIG_BYTES = 2 * 1024 * 1024

_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_BASIC_RE = re.compile(r"(?i)\bBasic\s+[A-Za-z0-9+/=]{4,}")
_URL_CREDENTIALS_RE = re.compile(
    r"(?i)\b(https?://)([^/\s:@]+):([^/\s@]+)@"
)
_KEY_VALUE_SECRET_RE = re.compile(
    r"(?i)\b([\w-]*(?:authorization|api[_-]?key|apikey|access[_-]?token|"
    r"refresh[_-]?token|token|secret|password|passwd|pwd|private[_-]?key|"
    r"cookie)[\w-]*)\s*[:=]\s*(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:sk|pk|ghp|gho|ghu|ghs|ghr|github_pat|xoxb|xoxp|xoxa|xoxr|AKIA)"
    r"[A-Za-z0-9_\-]{6,}\b"
)
_TELEGRAM_BOT_TOKEN_RE = re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b")
_WHITESPACE_RE = re.compile(r"\s+")


class BindAddressError(ValueError):
    """Raised when the dashboard is asked to bind to a non-loopback address."""


def validate_loopback_host(host: Any) -> str:
    """Allow only explicit loopback hosts: 127.0.0.1, localhost, ::1."""
    if not isinstance(host, str) or not host or host != host.strip():
        raise BindAddressError(
            "Dashboard host must be one of: 127.0.0.1, localhost, ::1"
        )
    normalized = host.lower()
    if normalized not in ALLOWED_LOOPBACK_HOSTS:
        raise BindAddressError(
            "Dashboard host must be one of: 127.0.0.1, localhost, ::1"
        )
    return normalized


def validate_port(port: Any) -> int:
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError("Dashboard port must be an integer between 0 and 65535")
    if not 0 <= port <= 65535:
        raise ValueError("Dashboard port must be an integer between 0 and 65535")
    return port


def _resolve_port(port: int | None) -> int:
    if port is not None:
        return validate_port(port)
    raw = os.environ.get("UAT_DASHBOARD_PORT")
    if raw is None or raw == "":
        return DEFAULT_PORT
    try:
        value = int(raw.strip(), 10)
    except (TypeError, ValueError):
        raise ValueError("UAT_DASHBOARD_PORT must be an integer") from None
    return validate_port(value)


def _path_from_env(
    explicit: str | os.PathLike[str] | None,
    env_name: str,
    default: Path,
) -> Path:
    if explicit is not None:
        return Path(explicit).expanduser()
    raw = os.environ.get(env_name)
    if raw is not None and raw.strip():
        return Path(raw).expanduser()
    return default


def clamp_task_limit(value: Any) -> int:
    """Clamp a task limit safely into 1..100 (default 20 on invalid input)."""
    if isinstance(value, bool):
        return DEFAULT_TASK_LIMIT
    if isinstance(value, int):
        return max(MIN_TASK_LIMIT, min(MAX_TASK_LIMIT, value))
    if isinstance(value, str):
        text = value.strip()
        if not text or len(text) > 12:
            return DEFAULT_TASK_LIMIT
        try:
            parsed = int(text, 10)
        except ValueError:
            return DEFAULT_TASK_LIMIT
        return max(MIN_TASK_LIMIT, min(MAX_TASK_LIMIT, parsed))
    return DEFAULT_TASK_LIMIT


def _read_text_readonly(
    path: Path,
    *,
    nofollow: bool = False,
    max_bytes: int = MAX_CONFIG_BYTES,
) -> str:
    """Read a regular file without writing anything; optionally reject symlink."""
    flags = os.O_RDONLY
    if nofollow:
        flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("path is not a regular file")
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            data = handle.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("file exceeds read limit")
        return data.decode("utf-8")
    finally:
        if fd >= 0:
            os.close(fd)


def _string_or_default(value: Any, default: str | None = None) -> str | None:
    return value if isinstance(value, str) else default


def _dedupe_strings(values: Iterable[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, str) and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _normalize_project(
    raw: Any,
    filename: str,
    errors: list[dict[str, str]],
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        errors.append({"file": filename, "reason": "invalid_record"})
        return None

    project_id = raw.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        errors.append({"file": filename, "reason": "invalid_project_id"})
        return None

    display_name = raw.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip():
        display_name = project_id

    status = _string_or_default(raw.get("status"), "UNKNOWN") or "UNKNOWN"

    verification = raw.get("verification")
    if isinstance(verification, dict):
        verification_status = _string_or_default(
            verification.get("status"), "UNKNOWN"
        ) or "UNKNOWN"
    else:
        verification_status = "UNKNOWN"

    access = raw.get("access")
    if not isinstance(access, dict):
        access = {}

    allowed_operations_raw = access.get("allowed_operations")
    if isinstance(allowed_operations_raw, list):
        allowed_operations = [
            item for item in allowed_operations_raw if isinstance(item, str)
        ]
    else:
        allowed_operations = []

    allowed_paths_raw = access.get("allowed_paths")
    allowed_paths_count = (
        len(allowed_paths_raw) if isinstance(allowed_paths_raw, list) else 0
    )

    # Schema v1 fixes execution_enabled to false. Never report or grant true.
    if access.get("execution_enabled") not in (False, None):
        errors.append(
            {"file": filename, "reason": "execution_enabled_not_permitted"}
        )
    execution_enabled = False

    local = raw.get("local")
    worktrees = (
        local.get("worktrees")
        if isinstance(local, dict) and isinstance(local.get("worktrees"), list)
        else []
    )
    verified_worktree_paths = [
        item["path"]
        for item in worktrees
        if isinstance(item, dict)
        and item.get("state") == "verified"
        and isinstance(item.get("path"), str)
    ]

    return {
        "project_id": project_id,
        "display_name": display_name,
        "status": status,
        "verification": {"status": verification_status},
        "execution_enabled": execution_enabled,
        "allowed_operations": allowed_operations,
        "allowed_paths_count": allowed_paths_count,
        "verified_worktree_paths": verified_worktree_paths,
    }


def scan_registry(registry_path: Path) -> dict[str, Any]:
    """Read registry *.json entries safely without following symlinks."""
    empty: dict[str, Any] = {
        "status": "missing",
        "count": 0,
        "projects": [],
        "errors": [],
    }
    try:
        exists = registry_path.exists()
    except OSError:
        return {**empty, "status": "unavailable"}
    if not exists:
        return empty
    try:
        if not registry_path.is_dir():
            return {**empty, "status": "unavailable"}
        entries = sorted(registry_path.iterdir(), key=lambda item: item.name)
    except OSError:
        return {**empty, "status": "unavailable"}

    projects: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for entry in entries:
        if not entry.name.endswith(".json"):
            continue
        try:
            if entry.is_symlink():
                errors.append({"file": entry.name, "reason": "symlink_skipped"})
                continue
            if not entry.is_file():
                errors.append(
                    {"file": entry.name, "reason": "not_regular_file"}
                )
                continue
        except OSError:
            errors.append({"file": entry.name, "reason": "unreadable"})
            continue
        try:
            text = _read_text_readonly(entry, nofollow=True)
            raw = json.loads(text)
        except (OSError, UnicodeDecodeError, ValueError):
            errors.append(
                {"file": entry.name, "reason": "invalid_json_or_unreadable"}
            )
            continue
        project = _normalize_project(raw, entry.name, errors)
        if project is not None:
            projects.append(project)

    projects.sort(key=lambda item: (item["project_id"], item["display_name"]))
    return {
        "status": "ok",
        "count": len(projects),
        "projects": projects,
        "errors": errors,
    }


def sanitize_error_summary(error: Any, max_length: int = 200) -> str | None:
    """Return a short, redacted single-line error summary or None."""
    if error is None:
        return None
    if isinstance(error, bytes):
        text = error.decode("utf-8", errors="replace")
    else:
        text = str(error)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if not text:
        return None
    if len(text) > 2048:
        text = text[:2048]
    text = _URL_CREDENTIALS_RE.sub(r"\1[REDACTED]@", text)
    text = _BEARER_RE.sub("Bearer [REDACTED]", text)
    text = _BASIC_RE.sub("Basic [REDACTED]", text)
    text = _KEY_VALUE_SECRET_RE.sub(r"\1=[REDACTED]", text)
    text = _KNOWN_TOKEN_RE.sub("[REDACTED]", text)
    text = _TELEGRAM_BOT_TOKEN_RE.sub("[REDACTED]", text)
    if len(text) > max_length:
        text = text[: max_length - 3].rstrip() + "..."
    return text


def _has_error_value(error: Any) -> bool:
    if error is None:
        return False
    if isinstance(error, bytes):
        return bool(error.strip())
    return bool(str(error).strip())


def _sqlite_readonly_uri(db_path: Path) -> str:
    quoted = urllib.parse.quote(str(db_path.resolve()), safe="/")
    return f"file:{quoted}?mode=ro"


def _open_readonly_connection(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(
        _sqlite_readonly_uri(db_path),
        uri=True,
        timeout=5.0,
    )
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only = ON")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def load_tasks(db_path: Path, limit: int = DEFAULT_TASK_LIMIT) -> dict[str, Any]:
    """Read recent tasks from SQLite using mode=ro only; never create files."""
    effective_limit = clamp_task_limit(limit)
    result: dict[str, Any] = {
        "status": "missing",
        "error": "task_database_missing",
        "limit": effective_limit,
        "total": 0,
        "tasks": [],
    }

    try:
        if not db_path.exists():
            return result
        if not db_path.is_file():
            return {
                **result,
                "status": "unavailable",
                "error": "task_database_not_regular_file",
            }
    except OSError:
        return {
            **result,
            "status": "unavailable",
            "error": "task_database_unavailable",
        }

    conn: sqlite3.Connection | None = None
    try:
        conn = _open_readonly_connection(db_path)
        rows = conn.execute(
            "SELECT task_id, status, project_dir, session_id, created_at, "
            "updated_at, error FROM tasks "
            "ORDER BY created_at DESC, task_id DESC LIMIT ?",
            (effective_limit,),
        ).fetchall()
        total_row = conn.execute(
            "SELECT COUNT(*) AS total FROM tasks"
        ).fetchone()
        total = int(total_row["total"]) if total_row is not None else 0
    except sqlite3.OperationalError:
        return {
            **result,
            "status": "unavailable",
            "error": "tasks_table_unavailable",
        }
    except sqlite3.Error:
        return {
            **result,
            "status": "unavailable",
            "error": "task_database_read_failed",
        }
    except OSError:
        return {
            **result,
            "status": "unavailable",
            "error": "task_database_unavailable",
        }
    finally:
        if conn is not None:
            conn.close()

    tasks: list[dict[str, Any]] = []
    for row in rows:
        raw_error = row["error"]
        has_error = _has_error_value(raw_error)
        tasks.append(
            {
                "task_id": _string_or_default(row["task_id"], "UNKNOWN")
                or "UNKNOWN",
                "status": _string_or_default(row["status"], "UNKNOWN")
                or "UNKNOWN",
                "project_dir": _string_or_default(row["project_dir"], "")
                or "",
                "session_id": _string_or_default(row["session_id"]),
                "created_at": _string_or_default(row["created_at"], "")
                or "",
                "updated_at": _string_or_default(row["updated_at"], "")
                or "",
                "has_error": has_error,
                "error_summary": (
                    sanitize_error_summary(raw_error) if has_error else None
                ),
            }
        )

    return {
        "status": "ok",
        "error": None,
        "limit": effective_limit,
        "total": total,
        "tasks": tasks,
    }


def _clean_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _level_sort_key(item: tuple[Any, Any]) -> tuple[int, int, str]:
    key = str(item[0])
    try:
        return (0, int(key), key)
    except ValueError:
        return (1, 0, key)


def _empty_routing(status: str, error: str | None) -> dict[str, Any]:
    return {
        "status": status,
        "error": error,
        "policy_status": "UNKNOWN",
        "paid_models_enabled": False,
        "automatic_paid_fallback": False,
        "levels": [],
        "roles": [],
        "role_candidates": {},
        "team_profiles": {},
        "budget": {
            "status": "UNKNOWN",
            "runtime_enforcement_wired": False,
            "actual_cost": "UNKNOWN",
        },
        "runtime_verification": RUNTIME_VERIFICATION_UNKNOWN,
        "execution_enabled": False,
    }


def load_routing(routing_path: Path) -> dict[str, Any]:
    """Read model-routing config read-only and summarize it without runtime claims."""
    try:
        if not routing_path.exists():
            return _empty_routing("missing", "routing_config_missing")
        if not routing_path.is_file():
            return _empty_routing("unavailable", "routing_config_unavailable")
    except OSError:
        return _empty_routing("unavailable", "routing_config_unavailable")

    try:
        text = _read_text_readonly(routing_path)
        data = json.loads(text)
    except (OSError, UnicodeDecodeError, ValueError):
        return _empty_routing("invalid", "routing_config_invalid")

    if not isinstance(data, dict):
        return _empty_routing("invalid", "routing_config_invalid")

    raw_levels = data.get("levels")
    levels: list[dict[str, Any]] = []
    if isinstance(raw_levels, dict):
        for key, raw_level in sorted(raw_levels.items(), key=_level_sort_key):
            if not isinstance(raw_level, dict):
                continue
            reviewer = raw_level.get("reviewer")
            levels.append(
                {
                    "level": str(key),
                    "name": _string_or_default(raw_level.get("name"), "UNKNOWN")
                    or "UNKNOWN",
                    "roles": _clean_string_list(raw_level.get("roles")),
                    "reviewer": reviewer if isinstance(reviewer, bool) else None,
                }
            )

    role_candidates: dict[str, list[str]] = {}
    raw_candidates = data.get("role_candidates")
    if isinstance(raw_candidates, dict):
        for role, models in raw_candidates.items():
            if isinstance(role, str):
                role_candidates[role] = _dedupe_strings(_clean_string_list(models))

    team_profiles: dict[str, dict[str, str]] = {}
    raw_profiles = data.get("team_profiles")
    if isinstance(raw_profiles, dict):
        for profile_name, mapping in raw_profiles.items():
            if not isinstance(profile_name, str) or not isinstance(mapping, dict):
                continue
            team_profiles[profile_name] = {
                str(role): model
                for role, model in mapping.items()
                if isinstance(role, str) and isinstance(model, str)
            }

    raw_budget = data.get("budget")
    if not isinstance(raw_budget, dict):
        raw_budget = {}
    budget_status = _string_or_default(
        raw_budget.get("status"), "UNKNOWN"
    ) or "UNKNOWN"
    runtime_wired = raw_budget.get("runtime_enforcement_wired")
    budget = {
        "status": budget_status,
        "runtime_enforcement_wired": (
            runtime_wired if isinstance(runtime_wired, bool) else False
        ),
        "actual_cost": "UNKNOWN",
    }

    paid_enabled = data.get("paid_models_enabled")
    automatic_fallback = data.get("automatic_paid_fallback")

    return {
        "status": "ok",
        "error": None,
        "policy_status": _string_or_default(data.get("status"), "UNKNOWN")
        or "UNKNOWN",
        "paid_models_enabled": (
            paid_enabled if isinstance(paid_enabled, bool) else False
        ),
        "automatic_paid_fallback": (
            automatic_fallback if isinstance(automatic_fallback, bool) else False
        ),
        "levels": levels,
        "roles": sorted(role_candidates.keys()),
        "role_candidates": role_candidates,
        "team_profiles": team_profiles,
        "budget": budget,
        "runtime_verification": RUNTIME_VERIFICATION_UNKNOWN,
        "execution_enabled": False,
    }


class DashboardApplication:
    """Read-only application facade used by the HTTP handler."""

    def __init__(
        self,
        *,
        registry_path: str | os.PathLike[str] | None = None,
        task_db_path: str | os.PathLike[str] | None = None,
        routing_path: str | os.PathLike[str] | None = None,
    ) -> None:
        self.registry_path = _path_from_env(
            registry_path, "UAT_REGISTRY_PATH", DEFAULT_REGISTRY_PATH
        )
        self.task_db_path = _path_from_env(
            task_db_path, "TASK_DB_PATH", DEFAULT_TASK_DB_PATH
        )
        self.routing_path = _path_from_env(
            routing_path, "UAT_MODEL_ROUTING_PATH", DEFAULT_ROUTING_PATH
        )

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "live": True,
            "ready": True,
            "component": COMPONENT_NAME,
            "read_only": True,
            "loopback_only": True,
            "execution_enabled": False,
            "execution_status": PRODUCTION_EXECUTION_DISABLED,
            "runtime_verification": RUNTIME_VERIFICATION_UNKNOWN,
            "cost": {"status": "UNKNOWN"},
        }

    @staticmethod
    def _build_status(
        registry: Mapping[str, Any],
        tasks: Mapping[str, Any],
        routing: Mapping[str, Any],
    ) -> dict[str, Any]:
        return {
            "component": COMPONENT_NAME,
            "status": "ok",
            "read_only": True,
            "loopback_only": True,
            "execution_enabled": False,
            "execution_status": PRODUCTION_EXECUTION_DISABLED,
            "counts": {
                "projects": registry["count"],
                "tasks": tasks["total"],
            },
            "cost": {
                "status": "UNKNOWN",
                "reason": "actual_cost_not_measured",
            },
            "runtime_verification": RUNTIME_VERIFICATION_UNKNOWN,
            "sources": {
                "registry": registry["status"],
                "tasks": tasks["status"],
                "routing": routing["status"],
            },
        }

    def status(self) -> dict[str, Any]:
        registry = scan_registry(self.registry_path)
        tasks = load_tasks(self.task_db_path, limit=1)
        routing = load_routing(self.routing_path)
        return self._build_status(registry, tasks, routing)

    def projects(self) -> dict[str, Any]:
        snapshot = scan_registry(self.registry_path)
        return {
            "component": COMPONENT_NAME,
            "read_only": True,
            "runtime_verification": RUNTIME_VERIFICATION_UNKNOWN,
            "status": snapshot["status"],
            "count": snapshot["count"],
            "projects": snapshot["projects"],
            "errors": snapshot["errors"],
        }

    def tasks(self, limit: Any = DEFAULT_TASK_LIMIT) -> dict[str, Any]:
        effective_limit = clamp_task_limit(limit)
        snapshot = load_tasks(self.task_db_path, limit=effective_limit)
        return {
            "component": COMPONENT_NAME,
            "read_only": True,
            "runtime_verification": RUNTIME_VERIFICATION_UNKNOWN,
            "status": snapshot["status"],
            "error": snapshot["error"],
            "limit": snapshot["limit"],
            "count": len(snapshot["tasks"]),
            "total": snapshot["total"],
            "tasks": snapshot["tasks"],
        }

    def routing(self) -> dict[str, Any]:
        snapshot = load_routing(self.routing_path)
        payload = {
            "component": COMPONENT_NAME,
            "read_only": True,
        }
        payload.update(snapshot)
        return payload

    def html_page(self) -> str:
        registry = scan_registry(self.registry_path)
        tasks = load_tasks(self.task_db_path, limit=DEFAULT_TASK_LIMIT)
        routing = load_routing(self.routing_path)
        status = self._build_status(registry, tasks, routing)
        return render_dashboard_html(
            status=status,
            registry=registry,
            tasks=tasks,
            routing=routing,
        )


def _esc(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "true" if value else "false"
    return html.escape(str(value), quote=True)


def _esc_list(values: Iterable[Any], empty: str = "—") -> str:
    items = [str(item) for item in values if isinstance(item, str) and item]
    if not items:
        return _esc(empty)
    return ", ".join(_esc(item) for item in items)


def _render_projects_section(registry: Mapping[str, Any]) -> str:
    parts = ["<section id=\"projects\"><h2>Проекты</h2>"]
    errors = registry.get("errors") or []
    if errors:
        parts.append("<div class=\"alert\"><strong>Ошибки реестра:</strong><ul>")
        for item in errors:
            if not isinstance(item, Mapping):
                continue
            parts.append(
                "<li><span class=\"mono\">"
                + _esc(item.get("file", "UNKNOWN"))
                + "</span> — "
                + _esc(item.get("reason", "unknown"))
                + "</li>"
            )
        parts.append("</ul></div>")

    projects = registry.get("projects") or []
    if not projects:
        parts.append("<p class=\"empty\">Проекты не найдены.</p>")
        parts.append("</section>")
        return "".join(parts)

    parts.append(
        "<div class=\"table-wrap\"><table><thead><tr>"
        "<th>ID</th><th>Название</th><th>Статус</th><th>Верификация</th>"
        "<th>Execution</th><th>Операции</th><th>Путей</th>"
        "<th>Проверенные worktree</th>"
        "</tr></thead><tbody>"
    )
    for project in projects:
        verification = project.get("verification")
        verification_status = (
            verification.get("status", "UNKNOWN")
            if isinstance(verification, Mapping)
            else "UNKNOWN"
        )
        worktree_paths = project.get("verified_worktree_paths") or []
        if worktree_paths:
            worktree_html = "<br>".join(
                "<span class=\"mono\">" + _esc(path) + "</span>"
                for path in worktree_paths
            )
        else:
            worktree_html = _esc("—")
        parts.append(
            "<tr>"
            f"<td class=\"mono\">{_esc(project.get('project_id'))}</td>"
            f"<td>{_esc(project.get('display_name'))}</td>"
            f"<td>{_esc(project.get('status'))}</td>"
            f"<td>{_esc(verification_status)}</td>"
            f"<td>{_esc(project.get('execution_enabled', False))}</td>"
            f"<td>{_esc_list(project.get('allowed_operations') or [])}</td>"
            f"<td>{_esc(project.get('allowed_paths_count', 0))}</td>"
            f"<td>{worktree_html}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></div></section>")
    return "".join(parts)


def _render_tasks_section(tasks: Mapping[str, Any]) -> str:
    parts = ["<section id=\"tasks\"><h2>Задачи</h2>"]
    status = tasks.get("status")
    if status != "ok":
        parts.append(
            "<p class=\"empty\">Хранилище задач недоступно ("
            + _esc(status)
            + "). Задачи не найдены.</p>"
        )
        parts.append("</section>")
        return "".join(parts)

    rows = tasks.get("tasks") or []
    total = tasks.get("total", 0)
    if not rows:
        parts.append("<p class=\"empty\">Задачи не найдены.</p>")
        parts.append("</section>")
        return "".join(parts)

    parts.append(
        "<p class=\"hint\">Показаны последние "
        + _esc(len(rows))
        + " из "
        + _esc(total)
        + ".</p>"
    )
    parts.append(
        "<div class=\"table-wrap\"><table><thead><tr>"
        "<th>ID</th><th>Статус</th><th>Проект</th><th>Сессия</th>"
        "<th>Создана</th><th>Обновлена</th><th>Ошибка</th>"
        "</tr></thead><tbody>"
    )
    for task in rows:
        error_text = (
            task.get("error_summary") if task.get("has_error") else "—"
        )
        if error_text is None or error_text == "":
            error_text = "—"
        parts.append(
            "<tr>"
            f"<td class=\"mono\">{_esc(task.get('task_id'))}</td>"
            f"<td>{_esc(task.get('status'))}</td>"
            f"<td class=\"mono\">{_esc(task.get('project_dir'))}</td>"
            f"<td class=\"mono\">{_esc(task.get('session_id'))}</td>"
            f"<td class=\"mono\">{_esc(task.get('created_at'))}</td>"
            f"<td class=\"mono\">{_esc(task.get('updated_at'))}</td>"
            f"<td>{_esc(error_text)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></div></section>")
    return "".join(parts)


def _render_routing_section(routing: Mapping[str, Any]) -> str:
    parts = ["<section id=\"routing\"><h2>Маршрутизация и модели</h2>"]
    if routing.get("status") != "ok":
        parts.append(
            "<p class=\"empty\">Конфигурация маршрутизации недоступна ("
            + _esc(routing.get("status"))
            + ", "
            + _esc(routing.get("error") or "unknown")
            + ").</p></section>"
        )
        return "".join(parts)

    budget = routing.get("budget")
    if not isinstance(budget, Mapping):
        budget = {}
    parts.append(
        "<div class=\"cards\">"
        f"<div class=\"card\"><span class=\"label\">Статус политики</span>"
        f"<strong>{_esc(routing.get('policy_status'))}</strong></div>"
        f"<div class=\"card\"><span class=\"label\">Paid models enabled</span>"
        f"<strong>{_esc(routing.get('paid_models_enabled'))}</strong></div>"
        f"<div class=\"card\"><span class=\"label\">Automatic paid fallback</span>"
        f"<strong>{_esc(routing.get('automatic_paid_fallback'))}</strong></div>"
        f"<div class=\"card\"><span class=\"label\">Статус бюджета</span>"
        f"<strong>{_esc(budget.get('status'))}</strong></div>"
        f"<div class=\"card\"><span class=\"label\">Runtime verification</span>"
        f"<strong>{_esc(routing.get('runtime_verification'))}</strong></div>"
        f"<div class=\"card\"><span class=\"label\">Actual cost</span>"
        f"<strong>{_esc(budget.get('actual_cost', 'UNKNOWN'))}</strong></div>"
        "</div>"
    )

    levels = routing.get("levels") or []
    parts.append("<h3>Уровни и роли</h3>")
    if not levels:
        parts.append("<p class=\"empty\">Уровни не заданы.</p>")
    else:
        parts.append(
            "<div class=\"table-wrap\"><table><thead><tr>"
            "<th>Уровень</th><th>Название</th><th>Роли</th><th>Reviewer</th>"
            "</tr></thead><tbody>"
        )
        for level in levels:
            if not isinstance(level, Mapping):
                continue
            reviewer = level.get("reviewer")
            reviewer_text = (
                "—" if reviewer is None else ("да" if reviewer else "нет")
            )
            parts.append(
                "<tr>"
                f"<td>{_esc(level.get('level'))}</td>"
                f"<td>{_esc(level.get('name'))}</td>"
                f"<td>{_esc_list(level.get('roles') or [])}</td>"
                f"<td>{_esc(reviewer_text)}</td>"
                "</tr>"
            )
        parts.append("</tbody></table></div>")

    role_candidates = routing.get("role_candidates") or {}
    parts.append("<h3>Кандидаты по ролям</h3>")
    if not role_candidates:
        parts.append("<p class=\"empty\">Кандидаты по ролям не заданы.</p>")
    else:
        parts.append("<div class=\"cards\">")
        for role in sorted(role_candidates.keys()):
            models = role_candidates.get(role) or []
            parts.append(
                "<div class=\"card\"><span class=\"label\">"
                + _esc(role)
                + "</span><div>"
                + _esc_list(models)
                + "</div></div>"
            )
        parts.append("</div>")

    team_profiles = routing.get("team_profiles") or {}
    parts.append("<h3>Профили команд</h3>")
    if not team_profiles:
        parts.append("<p class=\"empty\">Профили команд не заданы.</p>")
    else:
        parts.append("<div class=\"cards\">")
        for profile_name in sorted(team_profiles.keys()):
            mapping = team_profiles.get(profile_name) or {}
            rows = []
            if isinstance(mapping, Mapping):
                for role in sorted(mapping.keys()):
                    rows.append(
                        "<li><span class=\"label\">"
                        + _esc(role)
                        + "</span> <span class=\"mono\">"
                        + _esc(mapping.get(role))
                        + "</span></li>"
                    )
            parts.append(
                "<div class=\"card\"><strong>"
                + _esc(profile_name)
                + "</strong><ul class=\"compact\">"
                + "".join(rows)
                + "</ul></div>"
            )
        parts.append("</div>")
    parts.append("</section>")
    return "".join(parts)


def _render_status_section(status: Mapping[str, Any]) -> str:
    counts = status.get("counts")
    if not isinstance(counts, Mapping):
        counts = {}
    sources = status.get("sources")
    if not isinstance(sources, Mapping):
        sources = {}
    cost = status.get("cost")
    if not isinstance(cost, Mapping):
        cost = {"status": "UNKNOWN"}
    return (
        "<section id=\"status\"><h2>Статус и ограничения</h2>"
        "<div class=\"cards\">"
        "<div class=\"card\"><span class=\"label\">Компонент</span>"
        f"<strong>{_esc(status.get('component'))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Read-only</span>"
        f"<strong>{_esc(status.get('read_only'))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Loopback only</span>"
        f"<strong>{_esc(status.get('loopback_only'))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Execution enabled</span>"
        f"<strong>{_esc(status.get('execution_enabled'))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Режим execution</span>"
        f"<strong>{_esc(status.get('execution_status'))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Стоимость</span>"
        f"<strong>{_esc(cost.get('status'))}</strong>"
        "<span class=\"hint\">Фактическая стоимость не измеряется и не подтверждена.</span>"
        "</div>"
        "<div class=\"card\"><span class=\"label\">Runtime verification</span>"
        f"<strong>{_esc(status.get('runtime_verification'))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Проектов</span>"
        f"<strong>{_esc(counts.get('projects', 0))}</strong></div>"
        "<div class=\"card\"><span class=\"label\">Задач</span>"
        f"<strong>{_esc(counts.get('tasks', 0))}</strong></div>"
        "</div>"
        "<div class=\"table-wrap\"><table><thead><tr>"
        "<th>Источник данных</th><th>Статус</th>"
        "</tr></thead><tbody>"
        f"<tr><td>Реестр проектов</td><td>{_esc(sources.get('registry'))}</td></tr>"
        f"<tr><td>Хранилище задач (SQLite, mode=ro)</td><td>{_esc(sources.get('tasks'))}</td></tr>"
        f"<tr><td>Конфигурация маршрутизации</td><td>{_esc(sources.get('routing'))}</td></tr>"
        "</tbody></table></div>"
        "<ul class=\"limits\">"
        "<li>Только чтение: GET/HEAD, без управления, мутаций и записи данных.</li>"
        "<li>Production execution disabled: проекты и модели не запускаются.</li>"
        "<li>Runtime verification: UNKNOWN — доступность runtime не подтверждается.</li>"
        "<li>Стоимость: UNKNOWN — цифры и оценки не подставляются.</li>"
        "<li>Только loopback: внешние интерфейсы и внешние ресурсы не используются.</li>"
        "</ul>"
        "</section>"
    )


HTML_STYLE = """
:root {
  color-scheme: light;
  --bg: #f4f6f8;
  --surface: #ffffff;
  --ink: #17212b;
  --muted: #5c6b7a;
  --line: #dbe3ea;
  --accent: #1f5f8b;
  --ok-bg: #e7f4ec;
  --ok-ink: #155c34;
  --warn-bg: #fff4dc;
  --warn-ink: #7a4b00;
  --danger-bg: #fdeaea;
  --danger-ink: #8a1f1f;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 24px;
  background: var(--bg);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
  line-height: 1.45;
}
.page { max-width: 1280px; margin: 0 auto; }
header.hero {
  background: linear-gradient(135deg, #102a3c, #1f5f8b);
  color: #fff;
  padding: 24px 28px;
  border-radius: 14px;
  margin-bottom: 18px;
}
header.hero h1 { margin: 0 0 6px; font-size: 26px; }
header.hero p { margin: 0; opacity: 0.9; }
.badges { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.badge {
  display: inline-block;
  padding: 5px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.03em;
  background: #ffffff;
  color: #102a3c;
}
.badge.loopback { background: #d9efff; color: #0b4a73; }
.badge.disabled { background: #ffe4e4; color: #8a1f1f; }
.badge.unknown { background: #fff0cc; color: #704900; }
section {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 18px 20px;
  margin-bottom: 18px;
}
h2 { margin: 0 0 14px; font-size: 20px; }
h3 { margin: 18px 0 10px; font-size: 16px; }
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.card {
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 10px 12px;
  background: #fbfcfd;
  min-width: 0;
  overflow-wrap: anywhere;
}
.card .label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.card strong { font-size: 14px; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { border-bottom: 1px solid var(--line); padding: 8px 10px; text-align: left; vertical-align: top; }
th { background: #f0f4f7; font-weight: 700; white-space: nowrap; }
tr:last-child td { border-bottom: none; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; overflow-wrap: anywhere; }
.empty { color: var(--muted); font-style: italic; }
.hint { display: block; color: var(--muted); font-size: 12px; margin: 4px 0; }
.alert {
  background: var(--warn-bg);
  color: var(--warn-ink);
  border: 1px solid #f0d28a;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: 13px;
}
.alert ul { margin: 6px 0 0; padding-left: 18px; }
.compact { margin: 8px 0 0; padding-left: 18px; font-size: 12px; }
.compact li { margin-bottom: 3px; }
.limits { margin: 12px 0 0; padding-left: 20px; color: var(--muted); }
footer { color: var(--muted); font-size: 12px; text-align: center; padding: 8px 0 20px; }
"""


def render_dashboard_html(
    *,
    status: Mapping[str, Any],
    registry: Mapping[str, Any],
    tasks: Mapping[str, Any],
    routing: Mapping[str, Any],
) -> str:
    return "".join(
        [
            "<!DOCTYPE html><html lang=\"ru\"><head><meta charset=\"utf-8\">",
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
            "<title>UNIVERSAL-AI-TEAM — UAT Dashboard</title>",
            "<style>",
            HTML_STYLE,
            "</style></head><body><div class=\"page\">",
            "<header class=\"hero\">",
            "<h1>UNIVERSAL-AI-TEAM — Панель UAT</h1>",
            "<p>Read-only обзор локального состояния: проекты, задачи, "
            "маршрутизация и ограничения. Без управления и без запуска проектов.</p>",
            "<div class=\"badges\">",
            "<span class=\"badge\">READ-ONLY</span>",
            "<span class=\"badge loopback\">LOOPBACK ONLY</span>",
            "<span class=\"badge disabled\">PRODUCTION EXECUTION DISABLED</span>",
            "<span class=\"badge unknown\">COST: UNKNOWN</span>",
            "</div></header>",
            _render_status_section(status),
            _render_projects_section(registry),
            _render_tasks_section(tasks),
            _render_routing_section(routing),
            "<footer>UNIVERSAL-AI-TEAM UAT Dashboard · stdlib-only · "
            "read-only · loopback only</footer>",
            "</div></body></html>",
        ]
    )


class DashboardRequestHandler(BaseHTTPRequestHandler):
    server_version = "UAT-Dashboard/1.0"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def version_string(self) -> str:
        return self.server_version

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Never echo request lines, headers or query data to logs.
        return

    def _send_bytes(
        self,
        status_code: int,
        body: bytes,
        content_type: str,
        extra_headers: Iterable[tuple[str, str]] = (),
    ) -> None:
        self._response_started = True
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        for name, value in extra_headers:
            self.send_header(name, value)
        self.end_headers()
        if getattr(self, "command", "") != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    def _send_json(
        self,
        status_code: int,
        payload: Mapping[str, Any],
        extra_headers: Iterable[tuple[str, str]] = (),
    ) -> None:
        body = json.dumps(
            payload, ensure_ascii=False, sort_keys=True
        ).encode("utf-8")
        self._send_bytes(
            status_code,
            body,
            "application/json; charset=utf-8",
            extra_headers,
        )

    def _send_html(self, status_code: int, page: str) -> None:
        self._send_bytes(
            status_code,
            page.encode("utf-8"),
            "text/html; charset=utf-8",
        )

    def _method_not_allowed(self) -> None:
        self.close_connection = True
        self._send_json(
            405,
            {
                "error": {
                    "code": "method_not_allowed",
                    "message": "Only GET and HEAD are supported",
                },
                "read_only": True,
            },
            extra_headers=(("Allow", "GET, HEAD"),),
        )

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_PUT(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_PATCH(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_DELETE(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_TRACE(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_CONNECT(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def _dispatch(self) -> None:
        self._response_started = False
        try:
            self._route()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            self.close_connection = True
            if not getattr(self, "_response_started", False):
                try:
                    self._send_json(
                        500,
                        {
                            "error": {
                                "code": "internal_error",
                                "message": "Internal server error",
                            },
                            "read_only": True,
                        },
                    )
                except Exception:
                    pass

    def _route(self) -> None:
        try:
            parsed = urllib.parse.urlsplit(self.path)
        except ValueError:
            self._send_json(
                404,
                {
                    "error": {
                        "code": "not_found",
                        "message": "Endpoint not found",
                    },
                    "read_only": True,
                },
            )
            return
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        app: DashboardApplication = self.server.app

        if path == "/":
            self._send_html(200, app.html_page())
        elif path == "/health":
            self._send_json(200, app.health())
        elif path == "/api/status":
            self._send_json(200, app.status())
        elif path == "/api/projects":
            self._send_json(200, app.projects())
        elif path == "/api/tasks":
            raw_limit = query.get("limit", [None])[0]
            self._send_json(200, app.tasks(raw_limit))
        elif path == "/api/routing":
            self._send_json(200, app.routing())
        else:
            self._send_json(
                404,
                {
                    "error": {
                        "code": "not_found",
                        "message": "Endpoint not found",
                    },
                    "read_only": True,
                },
            )

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        try:
            status_code = int(code)
        except (TypeError, ValueError):
            status_code = 500
        safe_message = message or "HTTP error"
        self.close_connection = True
        self._response_started = True
        try:
            self._send_json(
                status_code,
                {
                    "error": {
                        "code": "http_error",
                        "message": safe_message,
                    },
                    "read_only": True,
                },
            )
        except Exception:
            pass


class DashboardHTTPServer(ThreadingHTTPServer):
    """Loopback-only threaded HTTP server for the read-only dashboard."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler] | None = None,
        *,
        registry_path: str | os.PathLike[str] | None = None,
        task_db_path: str | os.PathLike[str] | None = None,
        routing_path: str | os.PathLike[str] | None = None,
        app: DashboardApplication | None = None,
    ) -> None:
        if (
            not isinstance(server_address, tuple)
            or len(server_address) != 2
        ):
            raise BindAddressError(
                "Dashboard server address must be (host, port)"
            )
        host, port = server_address
        host = validate_loopback_host(host)
        port = validate_port(port)
        self.host = host
        self.port = port
        self.app = app if app is not None else DashboardApplication(
            registry_path=registry_path,
            task_db_path=task_db_path,
            routing_path=routing_path,
        )
        self.address_family = (
            socket.AF_INET6 if host == "::1" else socket.AF_INET
        )
        handler = RequestHandlerClass or DashboardRequestHandler
        super().__init__((host, port), handler)


def create_server(
    host: str | None = None,
    port: int | None = None,
    *,
    registry_path: str | os.PathLike[str] | None = None,
    task_db_path: str | os.PathLike[str] | None = None,
    routing_path: str | os.PathLike[str] | None = None,
) -> DashboardHTTPServer:
    """Create a loopback-only dashboard server (validates before binding)."""
    if host is None:
        env_host = os.environ.get("UAT_DASHBOARD_HOST")
        resolved_host = DEFAULT_HOST if env_host is None else env_host
    else:
        resolved_host = host
    resolved_host = validate_loopback_host(resolved_host)
    resolved_port = _resolve_port(port)
    return DashboardHTTPServer(
        (resolved_host, resolved_port),
        DashboardRequestHandler,
        registry_path=registry_path,
        task_db_path=task_db_path,
        routing_path=routing_path,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only loopback UAT Dashboard for UNIVERSAL-AI-TEAM "
            "(GET/HEAD only, stdlib only)."
        )
    )
    parser.add_argument(
        "--host",
        default=None,
        help=(
            "Loopback host: 127.0.0.1, localhost or ::1 "
            "(env UAT_DASHBOARD_HOST, default 127.0.0.1)"
        ),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port 0..65535 (env UAT_DASHBOARD_PORT, default 8787)",
    )
    parser.add_argument(
        "--registry-path",
        default=None,
        help="Project registry directory (env UAT_REGISTRY_PATH)",
    )
    parser.add_argument(
        "--task-db-path",
        default=None,
        help="SQLite TaskStore path, read-only (env TASK_DB_PATH)",
    )
    parser.add_argument(
        "--routing-path",
        default=None,
        help="Model routing JSON path (env UAT_MODEL_ROUTING_PATH)",
    )
    return parser


def _format_host_for_url(host: str, port: int) -> str:
    if ":" in host:
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        server = create_server(
            host=args.host,
            port=args.port,
            registry_path=args.registry_path,
            task_db_path=args.task_db_path,
            routing_path=args.routing_path,
        )
    except (ValueError, OSError) as exc:
        print(f"Dashboard startup error: {exc}", file=sys.stderr)
        return 2

    host, port = server.server_address[:2]
    print(
        "UAT Dashboard (read-only, loopback only) listening on "
        f"http://{_format_host_for_url(str(host), int(port))}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
