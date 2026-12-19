"""Conservative, read-only discovery of AI applications and configured endpoints.

This module never installs, starts, stops, configures, or authenticates to a
service. It inspects PATH and a small allowlist of user config files. Only
loopback endpoints are probed, using bounded HTTP GET requests without tokens.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from integrations.registry_core.models import IntegrationRecord, OperationResult, utc_now


APP_EXECUTABLES: dict[str, tuple[str, ...]] = {
    "opencode": ("opencode",),
    "hermes": ("hermes", "hermes-agent"),
    "ollama": ("ollama",),
    "lm_studio": ("lms",),
    "llama_cpp": ("llama-server", "llama.cpp"),
    "vllm": ("vllm",),
    "localai": ("local-ai",),
    "aider": ("aider",),
    "claude_code": ("claude",),
    "codex_cli": ("codex",),
    "continue": ("cn", "continue"),
}

LOCAL_PROBES: tuple[tuple[str, str, str], ...] = (
    ("ollama", "http://127.0.0.1:11434/api/tags", "ollama"),
    ("lm_studio", "http://127.0.0.1:1234/v1/models", "openai_compatible"),
    ("vllm", "http://127.0.0.1:8000/v1/models", "openai_compatible"),
    ("llama_cpp", "http://127.0.0.1:8080/health", "llama_cpp"),
    ("localai", "http://127.0.0.1:8080/v1/models", "openai_compatible"),
    ("jan", "http://127.0.0.1:1337/v1/models", "openai_compatible"),
)

CONFIG_RELATIVE_PATHS = (
    ".config/opencode/opencode.json",
    ".config/opencode/opencode.jsonc",
    ".config/litellm/config.yaml",
    ".continue/config.json",
)


def _stable_id(kind: str, value: str) -> str:
    return f"discovery.{kind}.{uuid.uuid5(uuid.NAMESPACE_URL, value).hex[:16]}"


def _safe_endpoint(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        host = parsed.hostname.lower()
        port = f":{parsed.port}" if parsed.port else ""
        path = parsed.path.rstrip("/")
        return f"{parsed.scheme.lower()}://{host}{port}{path}"
    except ValueError:
        return None


def _loopback_target(endpoint: str) -> tuple[str, int, str] | None:
    parsed = urlsplit(endpoint)
    host = parsed.hostname or ""
    if host not in {"127.0.0.1", "::1", "localhost"}:
        return None
    return host, parsed.port or (443 if parsed.scheme == "https" else 80), parsed.path or "/"


def _probe_loopback(endpoint: str, timeout: float = 0.35) -> str:
    target = _loopback_target(endpoint)
    if target is None:
        return "unknown"
    host, port, path = target
    connection_type = http.client.HTTPSConnection if endpoint.startswith("https:") else http.client.HTTPConnection
    connection = connection_type(host, port, timeout=timeout)
    try:
        connection.request("GET", path, headers={"Accept": "application/json", "User-Agent": "UAT-read-only-discovery/1"})
        response = connection.getresponse()
        if 200 <= response.status < 300:
            return "reachable"
        if response.status in {401, 403}:
            return "auth_required"
        return "unknown"
    except (OSError, socket.timeout, http.client.HTTPException):
        return "unknown"
    finally:
        connection.close()


def _json_endpoint_candidates(payload: Any) -> list[tuple[str, str]]:
    """Extract only provider names and base URLs; never copy credential fields."""
    found: list[tuple[str, str]] = []
    if not isinstance(payload, dict):
        return found
    providers = payload.get("provider")
    if isinstance(providers, dict):
        for name, config in providers.items():
            if not isinstance(config, dict):
                continue
            options = config.get("options") if isinstance(config.get("options"), dict) else {}
            raw = config.get("baseURL") or config.get("baseUrl") or options.get("baseURL") or options.get("baseUrl")
            endpoint = _safe_endpoint(raw)
            if endpoint:
                found.append((str(name), endpoint))
    for key in ("apiBase", "api_base", "baseURL", "baseUrl"):
        endpoint = _safe_endpoint(payload.get(key))
        if endpoint:
            found.append((key, endpoint))
    return found


class ReadOnlyDiscoveryAdapter:
    """Adapter that inventories executables, known local servers and config URLs."""

    adapter_id = "adapter.read-only-discovery"
    adapter_version = "1.0.0"
    supported_types = frozenset({"application", "model_runtime", "endpoint"})

    def __init__(self, home: str | Path | None = None, path: str | None = None) -> None:
        self.home = Path(home or Path.home())
        self.path = os.environ.get("PATH", "") if path is None else path
        self._last_scan: dict[str, IntegrationRecord] = {}

    def detect(self, context: dict[str, Any]) -> list[IntegrationRecord]:
        import shutil

        records: dict[str, IntegrationRecord] = {}
        for app_id, names in APP_EXECUTABLES.items():
            located = None
            for executable in names:
                located = shutil.which(executable, path=self.path)
                if located:
                    break
            record = IntegrationRecord(
                id=_stable_id("app", app_id), type="application",
                display_name=app_id.replace("_", " ").title(),
                adapter_id=self.adapter_id, adapter_version=self.adapter_version,
                install_state="installed" if located else "not_found",
                origin="local", capabilities=("discovery.read",), last_check_at=utc_now(),
            )
            records[record.id] = record

        for runtime_id, endpoint, protocol in LOCAL_PROBES:
            state = _probe_loopback(endpoint)
            if state == "unknown":
                continue
            record = IntegrationRecord(
                id=_stable_id("runtime", runtime_id), type="model_runtime", display_name=runtime_id.replace("_", " ").title(),
                adapter_id=self.adapter_id, adapter_version=self.adapter_version,
                install_state="unknown", connection_state="connected" if state == "reachable" else "unknown",
                runtime_state="unknown", health_state="unknown", origin="local", endpoint=endpoint,
                capabilities=("discovery.read", f"protocol.{protocol}"), last_check_at=utc_now(),
            )
            records[record.id] = record

        for relative in CONFIG_RELATIVE_PATHS:
            config_path = self.home / relative
            try:
                if not config_path.is_file() or config_path.stat().st_size > 2_000_000:
                    continue
                if config_path.suffix.lower() != ".json":
                    continue
                payload = json.loads(config_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            for provider, endpoint in _json_endpoint_candidates(payload):
                record = IntegrationRecord(
                    id=_stable_id("endpoint", f"{config_path}:{provider}:{endpoint}"), type="endpoint",
                    display_name=f"Configured endpoint ({provider})", adapter_id=self.adapter_id,
                    adapter_version=self.adapter_version, install_state="unknown", connection_state="unknown",
                    runtime_state="unknown", health_state="unknown", origin="remote" if not _loopback_target(endpoint) else "local",
                    endpoint=endpoint, capabilities=("discovery.read", "endpoint.configured"), last_check_at=utc_now(),
                )
                records[record.id] = record

        self._last_scan = records
        return sorted(records.values(), key=lambda item: (item.type, item.display_name, item.id))

    def inspect(self, integration_id: str) -> dict[str, Any]:
        record = self._last_scan.get(integration_id)
        if record is None:
            return {"status": "unknown", "reason": "not present in latest discovery snapshot"}
        return {"status": "observed", "record": record.to_dict(), "mode": "read_only"}

    def validate_config(self, config: dict[str, Any]) -> OperationResult:
        return OperationResult("unsupported", str(uuid.uuid4()), error="discovery adapter does not accept configuration")

    def connect(self, integration_id: str, config: dict[str, Any]) -> OperationResult:
        return OperationResult("unsupported", str(uuid.uuid4()), error="read-only discovery cannot connect or authenticate")

    def health_check(self, integration_id: str) -> OperationResult:
        record = self._last_scan.get(integration_id)
        health = "unknown" if record is None else record.health_state
        return OperationResult("partial", str(uuid.uuid4()), data={"health_state": health}, warnings=("discovery does not establish application health",))

    def capabilities(self, integration_id: str) -> tuple[str, ...]:
        return ("discovery.read",)

    def start(self, integration_id: str) -> OperationResult:
        return OperationResult("unsupported", str(uuid.uuid4()), error="read-only discovery never starts processes")

    def stop(self, integration_id: str) -> OperationResult:
        return OperationResult("unsupported", str(uuid.uuid4()), error="read-only discovery never stops processes")

    def get_logs(self, integration_id: str, cursor: str | None = None) -> dict[str, Any]:
        return {"status": "unsupported", "logs": []}
