"""Fail-closed loader for the central machine-readable project registry."""
from __future__ import annotations
import configparser
import json
import os
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

class RegistryError(ValueError):
    """Registry data is missing, invalid, ambiguous, or not enabled."""

READ_ONLY_OPERATIONS = frozenset({"read", "list", "glob", "grep"})
PROJECT_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

@dataclass(frozen=True)
class Project:
    project_id: str
    display_name: str
    root: Path
    allowed_paths: tuple[str, ...]
    allowed_operations: frozenset[str]
    repository_url: str
    allowed_branches: tuple[str, ...]

def default_registry_dir() -> Path:
    configured = os.environ.get("ADAPTER_REGISTRY_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "registry" / "projects"

def _validate_record(record: Any, source: Path) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise RegistryError(f"Invalid registry record: {source.name}")
    required = {"schema_version", "project_id", "display_name", "github", "local", "access", "status", "verification"}
    if not required.issubset(record) or record.get("schema_version") != 1:
        raise RegistryError(f"Incomplete or unsupported registry record: {source.name}")
    project_id = record.get("project_id")
    if not isinstance(project_id, str) or not PROJECT_ID_RE.fullmatch(project_id):
        raise RegistryError(f"Invalid project ID in {source.name}")
    github, local, access, verification = (record.get(k) for k in ("github", "local", "access", "verification"))
    if not all(isinstance(x, dict) for x in (github, local, access, verification)):
        raise RegistryError(f"Invalid registry sections: {source.name}")
    if not isinstance(github.get("repository_url"), str) or not github["repository_url"].startswith("https://github.com/"):
        raise RegistryError(f"Invalid repository URL: {source.name}")
    branches = github.get("allowed_branches")
    if not isinstance(branches, list) or not branches or not all(isinstance(x, str) and x for x in branches):
        raise RegistryError(f"Invalid allowed branches: {source.name}")
    if not isinstance(local.get("worktrees"), list):
        raise RegistryError(f"Invalid worktrees: {source.name}")
    paths, operations = access.get("allowed_paths"), access.get("allowed_operations")
    if not isinstance(paths, list) or not all(isinstance(x, str) and x for x in paths):
        raise RegistryError(f"Invalid allowed paths: {source.name}")
    for pattern in paths:
        if "\x00" in pattern or "\\" in pattern or pattern.startswith("/"):
            raise RegistryError(f"Unsafe allowed path pattern: {source.name}")
        if any(part in (".", "..") for part in PurePosixPath(pattern).parts):
            raise RegistryError(f"Unsafe allowed path pattern: {source.name}")
    if not isinstance(operations, list) or not set(operations).issubset(READ_ONLY_OPERATIONS):
        raise RegistryError(f"Unsupported operation in {source.name}")
    if access.get("execution_enabled") is not False:
        raise RegistryError(f"Execution must remain disabled: {source.name}")
    return record

def load_registry(registry_dir: Path | str | None = None) -> dict[str, dict[str, Any]]:
    directory = Path(registry_dir) if registry_dir is not None else default_registry_dir()
    try:
        root = directory.resolve(strict=True)
    except OSError as exc:
        raise RegistryError("Project registry directory is unavailable") from exc
    if not root.is_dir():
        raise RegistryError("Project registry path is not a directory")
    records: dict[str, dict[str, Any]] = {}
    for source in sorted(root.glob("*.json")):
        if source.is_symlink() or not source.is_file():
            raise RegistryError(f"Registry entries must be regular files: {source.name}")
        try:
            record = _validate_record(json.loads(source.read_text(encoding="utf-8")), source)
        except (OSError, json.JSONDecodeError) as exc:
            raise RegistryError(f"Cannot read registry entry: {source.name}") from exc
        project_id = record["project_id"]
        if source.stem != project_id:
            raise RegistryError(f"Registry filename must match project ID: {source.name}")
        if project_id in records:
            raise RegistryError(f"Duplicate project ID: {project_id}")
        records[project_id] = record
    return records

def list_projects(registry_dir: Path | str | None = None) -> list[dict[str, str]]:
    return [{"project_id": r["project_id"], "display_name": r["display_name"],
             "status": r["status"], "verification": r["verification"].get("status", "unknown")}
            for r in load_registry(registry_dir).values()]

def _git_directories(project_root: Path) -> tuple[Path, Path]:
    git_entry = project_root / ".git"
    if git_entry.is_symlink():
        raise RegistryError("Project Git metadata must not be a symlink")
    if git_entry.is_dir():
        git_dir = git_entry
    elif git_entry.is_file():
        pointer = git_entry.read_text(encoding="utf-8").strip()
        if not pointer.startswith("gitdir: "):
            raise RegistryError("Invalid linked-worktree Git pointer")
        raw_git_dir = Path(pointer[8:])
        git_dir = (project_root / raw_git_dir).resolve(strict=True) if not raw_git_dir.is_absolute() else raw_git_dir.resolve(strict=True)
    else:
        raise RegistryError("Project Git metadata is missing")
    if not git_dir.is_dir():
        raise RegistryError("Project Git directory is unavailable")
    common_dir = git_dir
    common_file = git_dir / "commondir"
    if common_file.exists():
        if common_file.is_symlink() or not common_file.is_file():
            raise RegistryError("Invalid linked-worktree common directory")
        raw_common = Path(common_file.read_text(encoding="utf-8").strip())
        common_dir = (git_dir / raw_common).resolve(strict=True) if not raw_common.is_absolute() else raw_common.resolve(strict=True)
    return git_dir, common_dir


def current_branch(project_root: Path) -> str:
    git_dir, _ = _git_directories(project_root)
    head = git_dir / "HEAD"
    if head.is_symlink() or not head.is_file():
        raise RegistryError("Project Git HEAD is unavailable")
    value = head.read_text(encoding="utf-8").strip()
    prefix = "ref: refs/heads/"
    if not value.startswith(prefix):
        raise RegistryError("Detached HEAD is not permitted for registered projects")
    branch = value[len(prefix):]
    if not branch or branch.startswith("/") or ".." in branch.split("/"):
        raise RegistryError("Invalid checked-out branch")
    return branch


def _canonical_github_remote(value: str) -> str:
    value = value.strip()
    ssh = re.fullmatch(r"git@github\\.com:([^/]+/[^/]+?)(?:\\.git)?", value)
    if ssh:
        return ssh.group(1).removesuffix(".git").lower()
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname != "github.com"
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise RegistryError("Project origin must be a credential-free GitHub URL")
    return parsed.path.strip("/").removesuffix(".git").lower()


def verify_repository_origin(project_root: Path, expected_url: str) -> None:
    _, common_dir = _git_directories(project_root)
    config_path = common_dir / "config"
    if config_path.is_symlink() or not config_path.is_file():
        raise RegistryError("Project Git remote configuration is unavailable")
    parser = configparser.RawConfigParser()
    try:
        parser.read(config_path, encoding="utf-8")
    except (OSError, configparser.Error) as exc:
        raise RegistryError("Cannot read project Git remote configuration") from exc
    section = next((name for name in parser.sections() if name.lower() == 'remote "origin"'), None)
    if section is None or not parser.has_option(section, "url"):
        raise RegistryError("Project origin remote is not configured")
    actual = _canonical_github_remote(parser.get(section, "url"))
    expected = _canonical_github_remote(expected_url)
    if actual != expected:
        raise RegistryError("Local worktree origin does not match registered repository")


def resolve_project(project_id: str, registry_dir: Path | str | None = None) -> Project:
    if not isinstance(project_id, str) or not PROJECT_ID_RE.fullmatch(project_id):
        raise RegistryError("Invalid project ID")
    record = load_registry(registry_dir).get(project_id)
    if record is None:
        raise RegistryError("Project is not registered")
    if record["status"] != "active_verified" or record["verification"].get("status") != "verified":
        raise RegistryError("Project is not verified for Adapter access")
    verified = [w for w in record["local"]["worktrees"] if isinstance(w, dict) and w.get("state") == "verified"]
    if len(verified) != 1:
        raise RegistryError("Project must have exactly one verified worktree")
    raw_path = verified[0].get("path")
    if not isinstance(raw_path, str) or not raw_path.startswith("/"):
        raise RegistryError("Verified worktree path must be absolute")
    try:
        root = Path(raw_path).resolve(strict=True)
    except OSError as exc:
        raise RegistryError("Verified project worktree is unavailable") from exc
    if not root.is_dir():
        raise RegistryError("Verified project worktree is not a directory")
    verify_repository_origin(root, record["github"]["repository_url"])
    branch = current_branch(root)
    if branch not in record["github"]["allowed_branches"]:
        raise RegistryError("Checked-out branch is not allowed for this project")
    access = record["access"]
    paths, operations = tuple(access["allowed_paths"]), frozenset(access["allowed_operations"])
    if not paths:
        raise RegistryError("Project has no allowed paths; access denied")
    if not operations or not operations.issubset(READ_ONLY_OPERATIONS):
        raise RegistryError("Project has no permitted read-only operations")
    return Project(project_id, record["display_name"], root, paths, operations,
                   record["github"]["repository_url"], tuple(record["github"]["allowed_branches"]))
