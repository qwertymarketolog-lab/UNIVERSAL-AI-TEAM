"""Narrow GitHub Contents API adapter for audit records.

All network I/O is behind an injectable transport for deterministic tests.
Writes are restricted to audit/reports and audit/tasks on non-main branches,
require optimistic-concurrency SHA, and validate records before sending.
No workflows, source code, config, merges or arbitrary GitHub actions are exposed.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from schema_validation import validate_record_for_path


class GitHubAdapterError(RuntimeError):
    pass


Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, Any]]]


def _default_transport(method: str, url: str, headers: dict[str, str],
                       body: bytes | None) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise GitHubAdapterError("GitHub response exceeds 2 MiB limit")
            return response.status, json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read(64 * 1024)
        # Do not include response bodies: they may contain sensitive data.
        raise GitHubAdapterError(f"GitHub API returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise GitHubAdapterError("GitHub API transport or response error") from None


class GitHubAuditClient:
    def __init__(self, owner: str, repo: str, branch: str, token: str,
                 transport: Transport | None = None) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner or ""):
            raise ValueError("invalid GitHub owner")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", repo or ""):
            raise ValueError("invalid GitHub repository")
        if not branch or branch == "main" or branch.startswith("main/"):
            raise ValueError("audit writes require a dedicated non-main branch")
        if not token or any(ch in token for ch in "\r\n"):
            raise ValueError("a valid GitHub token is required")
        self.owner, self.repo, self.branch = owner, repo, branch
        self._token = token
        self._transport = transport or _default_transport

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        }

    def _url(self, path: str) -> str:
        if not isinstance(path, str) or not path.startswith("audit/"):
            raise ValueError("GitHub adapter is restricted to audit/ paths")
        if path.startswith("/") or ".." in path.split("/") or "\\" in path:
            raise ValueError("invalid repository path")
        encoded = urllib.parse.quote(path, safe="/")
        return f"https://api.github.com/repos/{self.owner}/{self.repo}/contents/{encoded}"

    def read_file(self, path: str) -> dict[str, Any]:
        url = self._url(path) + "?" + urllib.parse.urlencode({"ref": self.branch})
        status, data = self._transport("GET", url, self._headers(), None)
        if status != 200 or not isinstance(data, dict):
            raise GitHubAdapterError(f"unexpected GitHub read response: HTTP {status}")
        return data

    def write_json(self, path: str, record: Any, *, expected_sha: str | None = None,
                   message: str) -> dict[str, Any]:
        if not path.endswith(".json"):
            raise ValueError("only JSON audit records may be written")
        validated = validate_record_for_path(path, record)
        if expected_sha is not None and not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
            raise ValueError("expected_sha must be a full Git blob SHA")
        if path.startswith("audit/reports/") and expected_sha is not None:
            raise ValueError("audit reports are immutable; overwrite is forbidden")
        # Without expected_sha the Contents API performs create-only semantics;
        # GitHub rejects an existing path. Updates must provide the current blob SHA.
        payload: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(
                (json.dumps(validated, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            ).decode("ascii"),
            "branch": self.branch,
        }
        if expected_sha:
            payload["sha"] = expected_sha
        status, data = self._transport(
            "PUT", self._url(path), self._headers(),
            json.dumps(payload).encode("utf-8"),
        )
        if status not in {200, 201} or not isinstance(data, dict):
            raise GitHubAdapterError(f"unexpected GitHub write response: HTTP {status}")
        return {
            "path": path,
            "branch": self.branch,
            "commit_sha": data.get("commit", {}).get("sha"),
            "content_sha": data.get("content", {}).get("sha"),
        }
