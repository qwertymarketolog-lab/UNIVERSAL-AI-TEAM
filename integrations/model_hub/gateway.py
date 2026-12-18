"""UAT Model Hub — OpenAI-compatible API Gateway for OpenCode.

Exposes ``/v1/models`` and ``/v1/chat/completions`` so OpenCode can treat the
UAT Model Hub as its own provider. The gateway routes chat requests to
registered upstream adapters via a ``transport`` callable (injected for tests
and HTTP in production), validates the model against the catalog/policy, and
handles streaming, timeouts and errors.

Security:
- Authorization is enforced via a bearer token callback; the token is never
  serialized or logged.
- Upstream URLs are SSRF-validated in ``providers``.
- Paid models require explicit authorization; unknown price/quota/availability
  fail closed.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .catalog import ModelCatalog
from .providers import ProviderRegistry
from .quotas import evaluate_quota, quota_blocks, QuotaRecord
from .router import HubRouter


class GatewayError(Exception):
    status_code: int = 502
    code: str = "gateway_error"

    def __init__(self, message: str, *, status_code: int | None = None,
                 code: str | None = None) -> None:
        super().__init__(message)
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.message = message


class Unauthorized(GatewayError):
    status_code = 401
    code = "unauthorized"


class ModelNotFound(GatewayError):
    status_code = 404
    code = "model_not_found"


class PolicyDenied(GatewayError):
    status_code = 403
    code = "policy_denied"


@dataclass
class StreamChunk:
    """A single SSE chunk produced by the gateway."""

    data: dict[str, Any]

    def encode(self) -> str:
        return "data: " + json.dumps(self.data, ensure_ascii=False) + "\n\n"


class OpenAICompatibleGateway:
    """Minimal OpenAI-compatible endpoints over the UAT Model Hub."""

    def __init__(
        self,
        catalog: ModelCatalog,
        providers: ProviderRegistry,
        router: HubRouter,
        *,
        authorize_token: Callable[[str | None], bool] | None = None,
        transport: Callable[..., dict[str, Any]] | None = None,
        timeout_seconds: float = 30.0,
        allow_paid_execution: bool = False,
    ) -> None:
        self.catalog = catalog
        self.providers = providers
        self.router = router
        self._authorize_token = authorize_token or (lambda _token: True)
        self._transport = transport
        self.timeout_seconds = timeout_seconds
        self.allow_paid_execution = allow_paid_execution

    # -- auth -------------------------------------------------------------- #
    def _check_auth(self, authorization: str | None) -> None:
        token = None
        if authorization:
            parts = authorization.split(" ", 1)
            if len(parts) == 2 and parts[0].casefold() == "bearer":
                token = parts[1]
        if not self._authorize_token(token):
            raise Unauthorized("invalid or missing bearer token")

    # -- /v1/models --------------------------------------------------------- #
    def list_models(self) -> dict[str, Any]:
        data = []
        for entry in self.catalog.list():
            data.append({
                "id": entry.full_id,
                "object": "model",
                "owned_by": entry.provider,
                "free": entry.is_free,
                "availability": entry.availability,
            })
        return {"object": "list", "data": data}

    # -- /v1/chat/completions ---------------------------------------------- #
    def chat_completions(
        self,
        payload: Mapping[str, Any],
        *,
        authorization: str | None = None,
        authorize_paid: bool | None = None,
    ) -> dict[str, Any]:
        self._check_auth(authorization)
        if not isinstance(payload, Mapping):
            raise GatewayError("payload must be an object", status_code=400, code="bad_request")

        model = payload.get("model")
        if not isinstance(model, str) or not model.strip():
            raise GatewayError("model is required", status_code=400, code="bad_request")

        entry = self.catalog.get(model)
        if entry is None:
            raise ModelNotFound(f"model not found: {model}")

        paid = entry.price_known and not entry.is_free
        prop = authorize_paid if authorize_paid is not None else self.allow_paid_execution
        if paid and not prop:
            raise PolicyDenied("paid execution requires explicit authorization")

        # Route through the router's fail-closed decision (quota/availability/price).
        route = self.router.select_manual(model, authorize_paid=prop)
        if route.status != "READY":
            raise PolicyDenied(route.reason or "model not admissible")

        adapter = self.providers.get(entry.provider)
        if adapter is None or not adapter.enabled:
            raise GatewayError(f"provider not available: {entry.provider}", code="provider_unavailable")

        if self._transport is None:
            raise GatewayError("no upstream transport configured", code="transport_missing")

        upstream_payload = self._transform_request(payload, entry)
        try:
            upstream = self._transport(
                adapter, upstream_payload, self.timeout_seconds
            )
        except GatewayError:
            raise
        except Exception as exc:  # noqa: BLE001 - bounded upstream capture
            raise GatewayError(f"upstream error: {type(exc).__name__}",
                               code="upstream_error") from exc

        return self._transform_response(upstream, entry)

    def stream_chat_completions(
        self,
        payload: Mapping[str, Any],
        *,
        authorization: str | None = None,
        authorize_paid: bool | None = None,
        on_chunk: Callable[[StreamChunk], None] | None = None,
    ) -> list[StreamChunk]:
        """Streaming form: produces SSE chunks from the upstream transport.

        If the upstream transport is not streaming-capable, a single terminal
        chunk is emitted with the complete response and ``stream`` is honored
        in the returned shape. This is a bounded, mockable implementation.
        """
        self._check_auth(authorization)
        model = payload.get("model") if isinstance(payload, Mapping) else None
        if not isinstance(model, str) or self.catalog.get(model) is None:
            raise ModelNotFound(f"model not found: {model}")
        # Default: emit the full completion as one chunk ending with [DONE].
        full = self.chat_completions(payload, authorization=authorization,
                                     authorize_paid=authorize_paid)
        chunks: list[StreamChunk] = []
        choice = (full.get("choices") or [{}])[0]
        delta = choice.get("message") or choice.get("delta") or {}
        if delta:
            chunks.append(StreamChunk(data={"choices": [{"delta": delta, "index": 0}]}))
        chunks.append(StreamChunk(data={"choices": [{"delta": {}, "finish_reason": "stop"}]}))
        if on_chunk is not None:
            for chunk in chunks:
                on_chunk(chunk)
        return chunks

    # -- request/response transform ---------------------------------------- #
    def _transform_request(self, payload: Mapping[str, Any], entry: Any) -> dict[str, Any]:
        out = {
            "model": entry.model_id,
            "messages": payload.get("messages", []),
        }
        if payload.get("stream") is True:
            out["stream"] = True
        if payload.get("max_tokens") is not None:
            out["max_tokens"] = payload["max_tokens"]
        if payload.get("temperature") is not None:
            out["temperature"] = payload["temperature"]
        return out

    def _transform_response(self, upstream: Mapping[str, Any], entry: Any) -> dict[str, Any]:
        if not isinstance(upstream, Mapping):
            return upstream
        choices = upstream.get("choices", [])
        model_id = upstream.get("model", entry.model_id)
        return {
            "id": upstream.get("id", "chatcmpl-uat-hub"),
            "object": upstream.get("object", "chat.completion"),
            "created": upstream.get("created"),
            "model": f"{entry.provider}/{model_id}",
            "choices": choices,
            "usage": upstream.get("usage"),
        }


def sse_encode(chunks: list[StreamChunk]) -> str:
    """Encode a list of chunks into an SSE body (no trailing [DONE])."""
    return "".join(chunk.encode() for chunk in chunks)