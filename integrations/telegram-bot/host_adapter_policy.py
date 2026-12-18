"""Host Adapter Policy — registry/routing-based enforcement for UATTaskService.

This module is intentionally pure standard library. It enforces project
registration, schema v1 access restrictions, and path containment before any
execution is authorized. It performs no filesystem mutation, network I/O, or
secret access.

The registry/schema is authoritative and fail-closed. Schema v1 permits only
read-only operations and requires ``access.execution_enabled`` to be exactly
``false``; mutation requests are always denied regardless of constructor or
environment flags.
"""
from __future__ import annotations

import json
import os
import posixpath
import stat
import sys
from pathlib import Path
from typing import Any

_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from integrations.shared.execution_contracts import (
    EC_PROJECT_ACCESS_DENIED,
    ExecutionRequest,
    ProjectAccessDenied,
)

READ_ONLY_OPERATIONS = frozenset({"read", "list", "glob", "grep"})


def _deny() -> None:
    raise ProjectAccessDenied(EC_PROJECT_ACCESS_DENIED)


class HostAdapterPolicy:
    """Fail-closed project registry and path containment policy.

    The project is resolved unambiguously from ``request.project_dir`` by
    matching a verified registry worktree; it is never inferred from directory
    basenames. ``execution_enabled`` and ``strict_containment`` are accepted
    for constructor compatibility, but registry/schema approval remains
    authoritative and containment is enforced with resolved paths whenever
    operator-level ``allowed_paths`` are configured.
    """

    def __init__(
        self,
        registry_path: str | Path | None = None,
        allowed_paths: tuple[str, ...] = (),
        execution_enabled: bool = False,
        strict_containment: bool = True,
    ) -> None:
        if registry_path is None:
            registry_path = os.environ.get("UAT_REGISTRY_PATH") or str(
                Path(__file__).resolve().parents[2] / "registry" / "projects"
            )
        self._registry_path = Path(registry_path)
        self._allowed_paths = tuple(allowed_paths) if allowed_paths else ()
        # Compatibility-only flag: it never enables mutation or bypasses the
        # registry/schema checks.
        self._execution_enabled = execution_enabled
        self._strict_containment = strict_containment

    def _load_registry_records(self) -> list[dict[str, Any]]:
        """Load and validate registry JSON files, failing closed on any issue."""
        if not self._registry_path.is_dir():
            _deny()
        try:
            entries = sorted(self._registry_path.iterdir(), key=lambda p: p.name)
        except OSError:
            _deny()
            return []
        records: list[dict[str, Any]] = []
        for source in entries:
            try:
                mode = source.lstat().st_mode
            except OSError:
                _deny()
                continue
            if stat.S_ISLNK(mode) or not stat.S_ISREG(mode):
                _deny()
            if source.suffix != ".json":
                # Regular non-JSON files (e.g. README.md) are not registry
                # records and are ignored; symlinks and special files above
                # remain fail-closed.
                continue
            try:
                record = json.loads(source.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                _deny()
            if not isinstance(record, dict):
                _deny()
            project_id = record.get("project_id")
            if not isinstance(project_id, str) or not project_id:
                _deny()
            if source.stem != project_id:
                _deny()
            records.append(record)
        return records

    @staticmethod
    def _record_matches(record: dict[str, Any], requested_root: Path) -> bool:
        if record.get("status") != "active_verified":
            return False
        verification = record.get("verification")
        if not isinstance(verification, dict) or verification.get("status") != "verified":
            return False
        local = record.get("local")
        if not isinstance(local, dict):
            return False
        worktrees = local.get("worktrees")
        if not isinstance(worktrees, list):
            return False
        verified = [
            entry
            for entry in worktrees
            if isinstance(entry, dict) and entry.get("state") == "verified"
        ]
        if len(verified) != 1:
            return False
        raw_path = verified[0].get("path")
        if (
            not isinstance(raw_path, str)
            or not raw_path.startswith("/")
            or "\x00" in raw_path
            or "\\" in raw_path
        ):
            return False
        try:
            verified_root = Path(raw_path).resolve(strict=True)
        except OSError:
            return False
        if not verified_root.is_dir() or verified_root != requested_root:
            return False
        github = record.get("github")
        if not isinstance(github, dict):
            return False
        repository_url = github.get("repository_url")
        if not isinstance(repository_url, str) or not repository_url.startswith(
            "https://github.com/"
        ):
            return False
        branches = github.get("allowed_branches")
        if (
            not isinstance(branches, list)
            or not branches
            or not all(isinstance(branch, str) and branch for branch in branches)
        ):
            return False
        access = record.get("access")
        if not isinstance(access, dict):
            return False
        allowed_paths = access.get("allowed_paths")
        if not isinstance(allowed_paths, list) or not allowed_paths:
            return False
        for pattern in allowed_paths:
            if not isinstance(pattern, str) or not pattern:
                return False
            if "\x00" in pattern or "\\" in pattern or pattern.startswith("/"):
                return False
            if any(part in (".", "..") for part in pattern.split("/")):
                return False
        operations = access.get("allowed_operations")
        if not isinstance(operations, list) or not operations:
            return False
        if not all(
            isinstance(operation, str) and operation in READ_ONLY_OPERATIONS
            for operation in operations
        ):
            return False
        if access.get("execution_enabled") is not False:
            return False
        return True

    @staticmethod
    def _resolve_project_dir(project_dir: str) -> Path:
        if (
            not isinstance(project_dir, str)
            or not project_dir
            or not project_dir.startswith("/")
            or "\x00" in project_dir
            or "\\" in project_dir
            or any(part == ".." for part in project_dir.split("/"))
        ):
            _deny()
        try:
            resolved = Path(project_dir).resolve(strict=True)
        except OSError:
            _deny()
            raise
        if not resolved.is_dir():
            _deny()
        return resolved

    def resolve_project_id(self, project_dir: str) -> str:
        """Return the single verified project_id for project_dir or deny."""
        target = self._resolve_project_dir(project_dir)
        records = self._load_registry_records()
        matches = [
            record["project_id"]
            for record in records
            if self._record_matches(record, target)
        ]
        if len(matches) != 1:
            _deny()
        return matches[0]

    @staticmethod
    def _valid_worktree_path(raw_path: Any) -> str | None:
        """Return a normalized absolute POSIX path, or None if unsafe.

        This is a purely syntactic check. It deliberately does not consult
        authorization state or the filesystem; callers must not treat the
        result as an execution grant.
        """
        if not isinstance(raw_path, str) or not raw_path:
            return None
        if not raw_path.startswith("/") or raw_path == "/":
            return None
        if raw_path.startswith("//"):
            return None
        if "\x00" in raw_path or "\\" in raw_path:
            return None
        if posixpath.normpath(raw_path) != raw_path:
            return None
        return raw_path

    @staticmethod
    def _worktree_paths(record: dict[str, Any]) -> list[Any]:
        local = record.get("local")
        if not isinstance(local, dict):
            return []
        worktrees = local.get("worktrees")
        if not isinstance(worktrees, list):
            return []
        return [
            entry.get("path")
            for entry in worktrees
            if isinstance(entry, dict)
        ]

    def find_project_dir(self, project_id: str) -> str | None:
        """Return the single recorded worktree path for project_id.

        This method is explicitly NON-authorizing. It never replaces
        ``resolve_project_id()`` or ``authorize()``; execution remains
        fail-closed and must still pass the full authorization path. It only
        performs a syntactic path check and returns no path when the record is
        missing, has zero or multiple worktrees, or has an unsafe path.
        """
        if not isinstance(project_id, str) or not project_id:
            return None
        records = self._load_registry_records()
        for record in records:
            if record.get("project_id") != project_id:
                continue
            valid_paths = [
                path
                for path in (
                    self._valid_worktree_path(raw)
                    for raw in self._worktree_paths(record)
                )
                if path is not None
            ]
            if len(valid_paths) != 1:
                return None
            return valid_paths[0]
        return None

    def list_projects(self) -> list[dict[str, Any]]:
        """Return sorted, safe registry metadata for display only.

        No filesystem paths, credentials or raw records are returned. This is
        read-only introspection; it does not grant execution access.
        """
        records = self._load_registry_records()
        projects: list[dict[str, Any]] = []
        for record in records:
            project_id = record.get("project_id")
            if not isinstance(project_id, str) or not project_id:
                continue
            display_name = record.get("display_name")
            if not isinstance(display_name, str) or not display_name:
                display_name = project_id
            verification = record.get("verification")
            verification_status = (
                verification.get("status")
                if isinstance(verification, dict)
                else None
            )
            access = record.get("access")
            access = access if isinstance(access, dict) else {}
            raw_operations = access.get("allowed_operations")
            allowed_operations = (
                [op for op in raw_operations if isinstance(op, str)]
                if isinstance(raw_operations, list)
                else []
            )
            valid_paths = [
                path
                for path in (
                    self._valid_worktree_path(raw)
                    for raw in self._worktree_paths(record)
                )
                if path is not None
            ]
            projects.append(
                {
                    "project_id": project_id,
                    "display_name": display_name,
                    "status": record.get("status"),
                    "verification_status": verification_status,
                    "execution_enabled": access.get("execution_enabled") is True,
                    "allowed_operations": allowed_operations,
                    "worktree_available": len(valid_paths) == 1,
                }
            )
        projects.sort(key=lambda item: item["project_id"])
        return projects

    def _check_operator_containment(self, project_dir: str) -> None:
        if not self._allowed_paths:
            return
        try:
            candidate = Path(project_dir).resolve(strict=True)
        except OSError:
            _deny()
            return
        if not candidate.is_dir():
            _deny()
        for raw_root in self._allowed_paths:
            if (
                not isinstance(raw_root, str)
                or not raw_root
                or not raw_root.startswith("/")
                or "\x00" in raw_root
                or "\\" in raw_root
            ):
                continue
            try:
                root = Path(raw_root).resolve(strict=True)
            except OSError:
                continue
            if not root.is_dir():
                continue
            try:
                candidate.relative_to(root)
            except ValueError:
                continue
            return
        _deny()

    def authorize(self, request: ExecutionRequest) -> None:
        """Enforce registry, mutation denial, and resolved path containment."""
        if not isinstance(request, ExecutionRequest):
            _deny()
        if request.is_mutation():
            _deny()
        self.resolve_project_id(request.project_dir)
        self._check_operator_containment(request.project_dir)


def build_policy_from_env(env_values: dict[str, str]) -> HostAdapterPolicy:
    """Build HostAdapterPolicy from parsed .env-style values.

    ``UAT_EXECUTION_ENABLED`` is accepted for backwards compatibility only; it
    cannot enable mutation or bypass registry/schema fail-closed checks.
    """
    registry_path = env_values.get("UAT_REGISTRY_PATH")
    allowed_paths_str = env_values.get("UAT_ALLOWED_PATHS", "")
    allowed_paths: list[str] = []
    for item in allowed_paths_str.split(","):
        item = item.strip()
        if item:
            allowed_paths.append(item)
    execution_enabled = (
        env_values.get("UAT_EXECUTION_ENABLED", "false").strip().lower() == "true"
    )
    strict_containment = (
        env_values.get("UAT_STRICT_CONTAINMENT", "true").strip().lower() != "false"
    )
    return HostAdapterPolicy(
        registry_path=registry_path,
        allowed_paths=tuple(allowed_paths) if allowed_paths else (),
        execution_enabled=execution_enabled,
        strict_containment=strict_containment,
    )
