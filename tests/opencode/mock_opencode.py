"""Stateful mock HTTP-сервер OpenCode API только для unittest.

Сервер слушает локальный 127.0.0.1:0 и не выполняет внешних сетевых вызовов.
Учётные данные test-user/test-pass фиктивные и нужны лишь для проверки
Basic Auth в тестах.
"""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

DEFAULT_AGENTS = [
    "lead",
    "architect",
    "coder",
    "qa",
    "auditor",
    "designer",
    "general",
]
DEFAULT_FREE_MODELS = [
    "opencode/deepseek-v4.1-flash-free",
    "opencode/flint-v1.1-free",
    "opencode/nemotron-3.5-lightning-free",
    "opencode/subq-savant-1.4-free",
]
MESSAGE_MODES = {"sync", "queued_then_done", "always_queued", "http_500"}


def provider_payload(active_models: Any = None) -> dict[str, Any]:
    """Сгруппировать provider/model в формат GET /provider."""
    if active_models is None:
        models_map = {name: "active" for name in DEFAULT_FREE_MODELS}
    elif isinstance(active_models, dict):
        models_map = {}
        for name, status in active_models.items():
            if isinstance(status, bool):
                status_text = "active" if status else "disabled"
            else:
                status_text = str(status)
            models_map[str(name)] = status_text
    else:
        models_map = {str(name): "active" for name in active_models}

    grouped: dict[str, dict[str, dict[str, str]]] = {}
    for full_name, status in models_map.items():
        if "/" in full_name:
            provider, model = full_name.split("/", 1)
        else:
            provider, model = "", full_name
        grouped.setdefault(provider, {})[model] = {"status": status}
    return {
        "all": [
            {"id": provider, "models": models}
            for provider, models in grouped.items()
        ]
    }


def agents_payload(names: Any = None) -> list[dict[str, str]]:
    """Сформировать список агентов OpenCode с режимами."""
    if names is None:
        names = DEFAULT_AGENTS
    return [
        {
            "name": str(name),
            "mode": "primary" if str(name) == "lead" else "subagent",
        }
        for name in names
    ]


class MockOpenCodeServer:
    """Управляемый mock OpenCode API с локальным HTTP-сервером."""

    def __init__(
        self,
        username: str = "test-user",
        password: str = "test-pass",
        agents: Any = None,
        active_models: Any = None,
        message_mode: str = "sync",
    ) -> None:
        if message_mode not in MESSAGE_MODES:
            raise ValueError("Недопустимый message_mode.")
        self.username = username
        self.password = password
        credentials = base64.b64encode(
            f"{username}:{password}".encode("utf-8")
        ).decode("ascii")
        self._expected_auth = "Basic " + credentials
        if isinstance(agents, (list, tuple)) and agents and isinstance(agents[0], dict):
            self.agents_data = list(agents)
        else:
            self.agents_data = agents_payload(agents)
        self.providers_data = provider_payload(active_models)
        self.message_mode = message_mode
        self.requests: list[dict[str, Any]] = []
        self.sessions: dict[str, dict[str, Any]] = {}
        self.created_session_order: list[str] = []
        self.aborted: list[str] = []
        self._counter = 0
        self._msg_counter = 0
        self._lock = threading.RLock()
        self._stopped = False

        self.on_create_session = None
        self.on_message_post = None
        self.on_messages_get = None

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._server.mock = self
        host, port = self._server.server_address[:2]
        self.host = host
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}"
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Остановить локальный сервер (идемпотентно)."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)

    def __enter__(self) -> "MockOpenCodeServer":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.stop()
        return False

    def _next_session_id_locked(self) -> str:
        self._counter += 1
        return f"ses_{self._counter:04d}"

    def _next_message_id_locked(self) -> str:
        self._msg_counter += 1
        return f"msg_{self._msg_counter:04d}"

    def _dispatch(
        self,
        method: str,
        handler: Any = None,
    ) -> tuple[int, Any]:
        """Обработать запрос от _Handler и вернуть (status, payload)."""
        if handler is None:
            path_text = "/global/health"
            headers: dict[str, str] = {}
            raw_body = b""
        else:
            path_text = handler.path
            headers = {str(k): str(v) for k, v in handler.headers.items()}
            length_text = handler.headers.get("Content-Length", "0")
            try:
                length = int(length_text)
            except (TypeError, ValueError):
                length = 0
            raw_body = handler.rfile.read(length) if length > 0 else b""

        parsed = urlsplit(path_text)
        path = parsed.path
        query = parse_qs(parsed.query)
        body: Any = None
        if raw_body:
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                body = None
        request = {
            "method": method,
            "path": path,
            "query": query,
            "headers": headers,
            "body": body,
            "raw_body": raw_body,
            "raw_body_len": len(raw_body),
        }
        with self._lock:
            self.requests.append(request)
        if headers.get("Authorization") != self._expected_auth:
            return 401, {"error": "unauthorized"}

        if method == "GET" and path == "/global/health":
            return 200, {"healthy": True, "version": "1.19.6"}
        if method == "GET" and path == "/agent":
            return 200, self.agents_data
        if method == "GET" and path == "/provider":
            return 200, self.providers_data
        if method == "POST" and path == "/session":
            if self.on_create_session is not None:
                hook_result = self.on_create_session(query, body)
                if hook_result is not None:
                    return hook_result
            if not isinstance(body, dict):
                return 400, {"error": "invalid session body"}
            with self._lock:
                sid = self._next_session_id_locked()
                title = str(body.get("title", ""))
                parent_id = body.get("parentID") if "parentID" in body else None
                directory = (query.get("directory") or [""])[0]
                session = {
                    "id": sid,
                    "title": title,
                    "parentID": parent_id,
                    "directory": directory,
                    "messages": [],
                    "_poll_count": 0,
                    "_pending_text": None,
                    "_agent": None,
                }
                self.sessions[sid] = session
                self.created_session_order.append(sid)
            return 200, {"id": sid}

        parts = path.strip("/").split("/") if path.strip("/") else []
        if (
            method == "POST"
            and len(parts) == 3
            and parts[0] == "session"
            and parts[2] == "abort"
        ):
            sid = parts[1]
            with self._lock:
                self.aborted.append(sid)
            return 200, {"ok": True}

        if (
            method == "POST"
            and len(parts) == 3
            and parts[0] == "session"
            and parts[2] == "message"
        ):
            sid = parts[1]
            if self.on_message_post is not None:
                hook_result = self.on_message_post(self, sid, body)
                if hook_result is not None:
                    return hook_result
            return self._default_message_post(sid, body)

        if (
            method == "GET"
            and len(parts) == 3
            and parts[0] == "session"
            and parts[2] == "message"
        ):
            sid = parts[1]
            if self.on_messages_get is not None:
                hook_result = self.on_messages_get(self, sid)
                if hook_result is not None:
                    return hook_result
            return self._default_messages_get(sid)

        return 404, {"error": "not found"}

    def _default_message_post(
        self, sid: str, body: Any
    ) -> tuple[int, Any]:
        with self._lock:
            session = self.sessions.get(sid)
            if session is None:
                return 404, {"error": "session not found"}
            if (
                not isinstance(body, dict)
                or "agent" not in body
                or not isinstance(body.get("model"), dict)
                or not isinstance(body.get("parts"), list)
            ):
                return 400, {"error": "invalid message body"}
            user_message = {
                "info": {
                    "role": "user",
                    "id": self._next_message_id_locked(),
                },
                "parts": body["parts"],
                "agent": body["agent"],
                "model": body["model"],
            }
            session["messages"].append(user_message)
            session["_agent"] = body["agent"]
            session["_pending_text"] = (
                f"Итог {body['agent']} ({session['title']})"
            )
            if self.message_mode == "sync":
                assistant = {
                    "info": {
                        "id": self._next_message_id_locked(),
                        "role": "assistant",
                        "status": "completed",
                        "finish": "stop",
                    },
                    "parts": [
                        {"type": "text", "text": session["_pending_text"]}
                    ],
                }
                session["messages"].append(assistant)
                return 200, assistant
            if self.message_mode == "queued_then_done":
                return 200, {
                    "info": {"role": "assistant", "status": "queued"},
                    "parts": [],
                }
            if self.message_mode == "always_queued":
                return 200, {
                    "status": "queued",
                    "info": {"role": "assistant"},
                    "parts": [],
                }
            return 500, {"error": "mock failure"}

    def _default_messages_get(self, sid: str) -> tuple[int, Any]:
        with self._lock:
            session = self.sessions.get(sid)
            if session is None:
                return 404, {"error": "session not found"}
            if self.message_mode == "queued_then_done":
                session["_poll_count"] += 1
                agent = session.get("_agent") or "agent"
                final_text = session.get("_pending_text") or f"Итог {agent}"
                if session["_poll_count"] <= 1:
                    return 200, [
                        {
                            "info": {
                                "role": "assistant",
                                "status": "running",
                            },
                            "parts": [
                                {
                                    "type": "text",
                                    "text": "частичный ответ",
                                }
                            ],
                        }
                    ]
                return 200, [
                    {
                        "info": {
                            "role": "assistant",
                            "status": "completed",
                            "finish": "stop",
                        },
                        "parts": [{"type": "text", "text": final_text}],
                    }
                ]
            if self.message_mode == "always_queued":
                return 200, [
                    {
                        "info": {"role": "assistant", "status": "running"},
                        "parts": [
                            {"type": "text", "text": "ещё выполняется"}
                        ],
                    }
                ]
            return 200, list(session["messages"])

    def requests_of(
        self,
        method: str | None = None,
        path_prefix: str | None = None,
    ) -> list[dict[str, Any]]:
        """Вернуть записанные запросы с фильтрацией по методу/пути."""
        with self._lock:
            items = list(self.requests)
        if method is not None:
            wanted = str(method).upper()
            items = [item for item in items if item["method"] == wanted]
        if path_prefix is not None:
            items = [
                item for item in items if item["path"].startswith(path_prefix)
            ]
        return items

    def session(self, sid: str) -> dict[str, Any] | None:
        """Вернуть состояние сессии по id или None."""
        with self._lock:
            return self.sessions.get(sid)

    def created_sessions(self) -> list[dict[str, Any]]:
        """Вернуть созданные сессии в порядке создания."""
        with self._lock:
            return [
                self.sessions[sid]
                for sid in self.created_session_order
                if sid in self.sessions
            ]

    def message_posts(self) -> list[dict[str, Any]]:
        """Вернуть запросы POST /session/{id}/message."""
        return [
            item
            for item in self.requests_of("POST")
            if item["path"].endswith("/message")
        ]


class _Handler(BaseHTTPRequestHandler):
    server_version = "MockOpenCode/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, payload: Any) -> None:
        try:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError):
            status = 500
            raw = b'{"error":"mock serialization error"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _handle(self, method: str) -> None:
        try:
            status, payload = self.server.mock._dispatch(method, self)
        except Exception:
            status, payload = 500, {"error": "mock handler error"}
        self._send(status, payload)

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")
