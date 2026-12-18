"""UAT Model Hub — provider registry (OpenAI-compatible adapters).

Providers are registered with a scheme/host allowlist. Arbitrary upstream URLs
are never taken from user input, and internal/loopback/link-local hosts are
denied (SSRF protection). Secrets (API keys) are read only from injected
resolvers and are never serialized or logged.
"""
from __future__ import annotations

import ipaddress
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Callable


class ProviderError(ValueError):
    """Raised when a provider registration or URL is invalid."""


# Hosts that must never be reached via the gateway (SSRF protection).
BLOCKED_HOSTS = frozenset({
    "localhost",
    "127.0.0.1",
    "::1",
    "0.0.0.0",
})

TRUSTED_ENDPOINTS = frozenset({
    "https://anymodel.org/v1",
    "https://api-llm.beget.com/v1",
})


def _host_of(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").casefold()
    return host


def is_private_host(host: str) -> bool:
    """True for loopback/private/link-local/reserved hosts (SSRF deny)."""
    if not host:
        return True
    if host in BLOCKED_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host.endswith(".local") or host.endswith(".internal")
    return (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_upstream_url(url: Any, *, allow_any_https: bool = False) -> str:
    """Validate an upstream base URL (SSRF-fail-closed).

    Only HTTPS to a non-private host is allowed. By default only explicitly
    trusted endpoints are accepted; ``allow_any_https`` relaxes to any
    non-private HTTPS host for operator-approvable providers.
    """
    if not isinstance(url, str) or not url.strip():
        raise ProviderError("upstream url is required")
    text = url.strip()
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme.casefold() != "https":
        raise ProviderError("upstream url must use https")
    if parsed.username or parsed.password:
        raise ProviderError("upstream url must not contain credentials")
    host = _host_of(text)
    if not host:
        raise ProviderError("upstream url has no host")
    if is_private_host(host):
        raise ProviderError("upstream url must not target a private/internal host")
    normalized = f"https://{host}{parsed.path.rstrip('/')}"
    if allow_any_https:
        return normalized
    if normalized not in TRUSTED_ENDPOINTS:
        raise ProviderError("upstream url is not a trusted endpoint")
    return normalized


@dataclass(frozen=True)
class ProviderAdapter:
    name: str
    base_url: str
    api_key_resolver: Callable[[], str]
    timeout_seconds: float = 30.0
    enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ProviderError("provider name is required")
        object.__setattr__(self, "base_url", validate_upstream_url(self.base_url))
        if not callable(self.api_key_resolver):
            raise ProviderError("api_key_resolver must be callable")


class ProviderRegistry:
    """Registry of registered OpenAI-compatible provider adapters."""

    def __init__(self) -> None:
        self._adapters: dict[str, ProviderAdapter] = {}

    def register(self, adapter: ProviderAdapter) -> None:
        if not isinstance(adapter, ProviderAdapter):
            raise ProviderError("adapter must be a ProviderAdapter")
        key = adapter.name.casefold()
        self._adapters[key] = adapter

    def unregister(self, name: str) -> None:
        self._adapters.pop(name.casefold(), None)

    def get(self, name: str) -> ProviderAdapter | None:
        return self._adapters.get(name.casefold())

    def names(self) -> list[str]:
        return sorted(a.name for a in self._adapters.values())

    def list(self) -> list[dict[str, Any]]:
        """Return providers without exposing API keys."""
        return [
            {
                "name": a.name,
                "base_url": a.base_url,
                "timeout_seconds": a.timeout_seconds,
                "enabled": a.enabled,
            }
            for a in sorted(self._adapters.values(), key=lambda x: x.name)
        ]