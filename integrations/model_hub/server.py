"""UAT Model Hub — stdlib HTTP server (OpenAI-compatible gateway).

Binds exclusively to 127.0.0.1 by default. Exposes:

- GET  /v1/models
- POST /v1/chat/completions  (non-stream and stream)

Authentication is bearer-token based via ``UAT_MODEL_HUB_TOKEN``; a missing or
incorrect token is refused. The server never logs the token or any upstream
secret, rejects oversized bodies, and only routes upstream through registered
``ProviderAdapter`` entries (never accepting upstream URLs from user input).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .gateway import GatewayError, OpenAICompatibleGateway, Unauthorized

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
TOKEN_ENV = "UAT_MODEL_HUB_TOKEN"
MAX_BODY_BYTES = 1_000_000
READ_TIMEOUT_SECONDS = 30.0


class _ThreadingHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server with read timeout and request-body limit."""

    daemon_threads = True
    allow_reuse_address = True


class ModelHubHTTPServer:
    """Runnable facade around the stdlib HTTP server.

    ``gateway`` must be an ``OpenAICompatibleGateway`` wired to the catalog,
    provider registry and router. ``token`` is the bearer token (from
    ``UAT_MODEL_HUB_TOKEN``); a None/empty token disables graceful auth compare
    but still refuses requests (fail-closed) unless a token is configured.
    """

    def __init__(
        self,
        gateway: OpenAICompatibleGateway,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        token: str | None = None,
        max_body_bytes: int = MAX_BODY_BYTES,
    ) -> None:
        if gateway is None:
            raise ValueError("gateway is required")
        self.gateway = gateway
        self.host = host
        self.port = port
        self._token = token or None
        self._max_body = max_body_bytes
        self._httpd: _ThreadingHTTPServer | None = None

    # -- lifecycle --------------------------------------------------------- #
    def start(self) -> None:
        """Bind and start serving on a background thread (blocking accept)."""
        token = self._token
        gateway = self.gateway
        max_body = self._max_body

        host, port = self.host, self.port

        class Handler(BaseHTTPRequestHandler):
            server_version = "UAT-Model-Hub/1.0"
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:  # noqa: D401
                # Suppress the default stderr access logging (no secrets/tokens).
                return

            def _authorized(self) -> bool:
                if token is None or token == "":
                    return False
                header = self.headers.get("Authorization", "")
                if not header.casefold().startswith("bearer "):
                    return False
                supplied = header.split(" ", 1)[1].strip()
                # Constant-time-ish compare to avoid trivial timing leaks.
                return _safe_equal(supplied, token)

            def _send_json(self, status: int, body: Any) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_body(self) -> dict[str, Any]:
                length = self.headers.get("Content-Length")
                if length is None:
                    return {}
                try:
                    size = int(length)
                except ValueError:
                    return {}
                if size > max_body:
                    self._send_json(413, {"error": {"message": "request body too large",
                                                    "code": "body_too_large"}})
                    raise _Abort()
                raw = self.rfile.read(size)
                if not raw:
                    return {}
                try:
                    return json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(400, {"error": {"message": "invalid JSON",
                                                    "code": "bad_request"}})
                    raise _Abort()

            def do_GET(self) -> None:
                if not self._authorized():
                    self._send_json(401, {"error": {"message": "unauthorized",
                                                    "code": "unauthorized"}})
                    return
                if self.path.rstrip("/") == "/v1/models":
                    try:
                        self._send_json(200, gateway.list_models())
                    except Exception as exc:  # noqa: BLE001
                        self._send_json(500, _error_body(exc))
                    return
                self._send_json(404, {"error": {"message": "not found", "code": "not_found"}})

            def do_POST(self) -> None:
                if not self._authorized():
                    self._send_json(401, {"error": {"message": "unauthorized",
                                                    "code": "unauthorized"}})
                    return
                if self.path.rstrip("/") != "/v1/chat/completions":
                    self._send_json(404, {"error": {"message": "not found",
                                                    "code": "not_found"}})
                    return
                try:
                    payload = self._read_body()
                    _apply_budget_headers(payload, self.headers)
                    stream = bool(payload.get("stream")) if isinstance(payload, dict) else False
                    auth = self.headers.get("Authorization", "")
                    if stream:
                        self._handle_stream(payload, auth)
                    else:
                        result = gateway.chat_completions(payload, authorization=auth)
                        self._send_json(200, result)
                except _Abort:
                    return
                except Unauthorized:
                    self._send_json(401, {"error": {"message": "unauthorized",
                                                    "code": "unauthorized"}})
                except GatewayError as exc:
                    self._send_json(exc.status_code, {"error": {
                        "message": exc.message, "code": exc.code}})
                except Exception as exc:  # noqa: BLE001
                    self._send_json(502, _error_body(exc))

            def _handle_stream(self, payload: dict[str, Any], auth: str) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    # Route streaming through the gateway's bounded chunk path.
                    from .gateway import sse_encode
                    chunks = gateway.stream_chat_completions(
                        payload, authorization=auth)
                    self.wfile.write(sse_encode(chunks).encode("utf-8"))
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except GatewayError as exc:
                    # SSE error frame (no secrets).
                    self.wfile.write(
                        ("data: " + json.dumps({"error": {"code": exc.code,
                                                          "message": exc.message}},
                                               ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                finally:
                    self.close_connection = True

        self._httpd = _ThreadingHTTPServer((host, port), Handler)
        self._httpd.timeout = READ_TIMEOUT_SECONDS

        import threading
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


def _apply_budget_headers(payload: Any, headers: Any) -> None:
    """Merge trusted OpenCode plugin headers into request budget metadata."""
    if not isinstance(payload, dict):
        return
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    task_id = headers.get("x-uat-task-id")
    request_id = headers.get("x-uat-request-id")
    budget_raw = headers.get("x-uat-budget-rub")
    if isinstance(task_id, str) and task_id.strip() and len(task_id) <= 256:
        metadata["task_id"] = task_id.strip()
    if isinstance(request_id, str) and request_id.strip() and len(request_id) <= 256:
        metadata["request_id"] = request_id.strip()
    if isinstance(budget_raw, str) and budget_raw.isdigit():
        budget = int(budget_raw)
        if budget in {30, 60, 90, 120}:
            metadata["budget_rub"] = budget
    if metadata:
        payload["metadata"] = metadata


class _Abort(Exception):
    """Internal control-flow exception to stop a handler without logging."""


def _safe_equal(a: str, b: str) -> bool:
    if len(a) != len(b):
        return False
    result = 0
    for x, y in zip(a, b):
        result |= ord(x) ^ ord(y)
    return result == 0


def _error_body(exc: Exception) -> dict[str, Any]:
    name = type(exc).__name__
    return {"error": {"message": f"gateway error: {name}", "code": "gateway_error"}}


def build_default_server(
    gateway: OpenAICompatibleGateway,
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    token: str | None = None,
) -> ModelHubHTTPServer:
    """Build the server, resolving the token from env if not supplied."""
    tok = token if token is not None else os.environ.get(TOKEN_ENV)
    return ModelHubHTTPServer(gateway, host=host, port=port, token=tok)


def _load_environment_file() -> None:
    """Load simple KEY=VALUE entries without executing the file as shell code."""
    from pathlib import Path
    import shlex

    configured = (
        os.environ.get("UAT_MODEL_HUB_ENV_FILE")
        or os.environ.get("OPENCODE_ENV_FILE")
        or "/root/.config/opencode/server.env"
    )
    path = Path(configured)
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        if not key or not (key[0].isalpha() or key[0] == "_"):
            continue
        if not all(c.isalnum() or c == "_" for c in key):
            continue
        if key in os.environ:
            continue

        try:
            parts = shlex.split(value, comments=True, posix=True)
        except ValueError:
            continue
        os.environ[key] = " ".join(parts)


def main() -> int:  # pragma: no cover - entrypoint only
    """CLI entrypoint: build a server from environment and run forever."""
    import argparse

    _load_environment_file()

    parser = argparse.ArgumentParser(description="UAT Model Hub gateway")
    parser.add_argument("--host", default=os.environ.get("UAT_MODEL_HUB_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get("UAT_MODEL_HUB_PORT", DEFAULT_PORT)))
    parser.add_argument("--token-env", default=TOKEN_ENV)
    args = parser.parse_args()

    token = os.environ.get(args.token_env)
    if not token:
        print(f"ERROR: {args.token_env} is not set; refusing to start.", flush=True)
        return 2

    # Bootstrap the catalog from trusted sources (OpenCode free declares as
    # UNKNOWN price, AnyModel sync best-effort, Beget declared mappings).
    # Idempotent; persists atomically when a store path is configured.
    from .bootstrap import bootstrap_catalog
    from .router import HubRouter
    from .gateway import OpenAICompatibleGateway
    from .transport import openai_chat_transport
    from .budget import TaskBudgetLedger
    from .opencode_fallback import OpenCodeCLIFallback

    persist_path = os.environ.get("UAT_MODEL_HUB_STORE") or None
    budget_path = os.environ.get("UAT_MODEL_HUB_BUDGET_DB") or str(
        Path.home() / ".local" / "state" / "uat-model-hub" / "budget.sqlite3"
    )
    budget_ledger = TaskBudgetLedger(budget_path)
    free_models = frozenset(
        item.strip() for item in os.environ.get(
            "UAT_MODEL_HUB_FREE_FALLBACK_MODELS",
            "opencode/deepseek-v4.1-flash-free",
        ).split(",") if item.strip()
    )
    free_fallback = None
    if os.environ.get("UAT_MODEL_HUB_ENABLE_OPENCODE_FREE_FALLBACK", "false").casefold() == "true":
        free_fallback = OpenCodeCLIFallback(
            allowed_models=free_models,
            agent=os.environ.get("UAT_MODEL_HUB_FREE_FALLBACK_AGENT", "uat-budget-free-fallback"),
            binary=os.environ.get("UAT_MODEL_HUB_OPENCODE_BIN", "opencode"),
        )
    catalog, providers, bootstrap_result = bootstrap_catalog(
        persist_path=persist_path)
    router = HubRouter(catalog)
    gateway = OpenAICompatibleGateway(
        catalog, providers, router,
        transport=openai_chat_transport,
        allow_paid_execution=os.environ.get("UAT_MODEL_HUB_ALLOW_PAID", "false").casefold() == "true",
        budget_ledger=budget_ledger,
        free_fallback=free_fallback,
        free_fallback_models=free_models,
    )
    server = ModelHubHTTPServer(gateway, host=args.host, port=args.port, token=token)
    print(
        f"UAT Model Hub listening on http://{args.host}:{args.port} "
        f"(bootstrap: {json.dumps(bootstrap_result.to_dict())})",
        flush=True,
    )
    try:
        server.start()
        import time
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.stop()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())