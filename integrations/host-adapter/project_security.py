"""Project-root and path policy helpers for Host Adapter."""
from __future__ import annotations
import fnmatch
from pathlib import Path, PurePosixPath
from project_registry import Project, READ_ONLY_OPERATIONS

class AccessDenied(ValueError):
    """Requested project operation or path is outside the registry policy."""

def _relative_path(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise AccessDenied("A relative project path is required")
    if "\\" in value:
        raise AccessDenied("Backslash paths are not accepted")
    path = PurePosixPath(value)
    if path.is_absolute() or value.startswith("/") or any(p in (".", "..") for p in value.split("/")):
        raise AccessDenied("Path traversal or absolute paths are not allowed")
    return path

def authorize_path(project: Project, relative_path: str, operation: str) -> Path:
    if operation not in READ_ONLY_OPERATIONS or operation not in project.allowed_operations:
        raise AccessDenied("Operation is not permitted for this project")
    relative = _relative_path(relative_path)
    try:
        resolved = project.root.joinpath(*relative.parts).resolve(strict=False)
        resolved.relative_to(project.root)
    except (OSError, ValueError) as exc:
        raise AccessDenied("Path escapes the registered project root") from exc
    if not any(fnmatch.fnmatchcase(relative.as_posix(), pattern) for pattern in project.allowed_paths):
        raise AccessDenied("Path is not included in the project allowlist")
    return resolved

def opencode_permission_rules(project: Project) -> dict[str, object]:
    """Return the OpenCode V1 permission-map shape (not V2 rule objects).

    Unknown permission categories are denied. File reads are allowed only for
    registry paths; environment files and external directories stay denied.
    """
    read_rules: dict[str, str] = {pattern: "allow" for pattern in project.allowed_paths}
    read_rules["*.env*"] = "deny"
    read_rules["**/*.env*"] = "deny"
    return {
        "*": "deny",
        "read": read_rules,
        "external_directory": {"*": "deny"},
    }

def assert_session_project(project: Project, stored_project_id: str, stored_directory: str) -> None:
    if stored_project_id != project.project_id:
        raise AccessDenied("Session project does not match registry project")
    try:
        stored_root = Path(stored_directory).resolve(strict=True)
    except OSError as exc:
        raise AccessDenied("Stored session directory is unavailable") from exc
    if stored_root != project.root:
        raise AccessDenied("Session directory no longer matches registered project root")
