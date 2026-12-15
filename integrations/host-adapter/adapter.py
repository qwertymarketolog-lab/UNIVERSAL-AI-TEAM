#!/usr/bin/env python3
"""Loopback-only, HMAC-authenticated, registry-routed OpenCode staging adapter.

Only verified projects and explicitly allowlisted read-only paths/operations
may create or continue a staging session. No shell endpoint.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from audit import audit_event
from pc_audit import inventory_root
from project_registry import RegistryError, resolve_project
from project_security import AccessDenied, assert_session_project

HOST = "127.0.0.1"
PORT = int(os.environ.get("ADAPTER_PORT", "8765"))
SECRET_FILE = Path(os.environ.get("ADAPTER_ENV_FILE", "/root/.config/rusturisto/adapter.env"))
OPENCODE_ENV_FILE = Path(os.environ.get("OPENCODE_ENV_FILE", "/root/.config/opencode/server.env"))
OPENCODE_URL = os.environ.get("OPENCODE_URL", "http://127.0.0.1:4096").rstrip("/")
SESSIONS_DIR = Path(os.environ.get("ADAPTER_SESSIONS_DIR", "/var/lib/universal-ai-team/sessions"))
MAX_BODY = 32_000
NONCES: dict[str, float] = {}
LOCK = threading.Lock()


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("'\"")
    return values


def secret() -> bytes:
    value = read_env(SECRET_FILE).get("ADAPTER_SECRET", "")
    if len(value) < 32:
        raise RuntimeError("ADAPTER_SECRET missing or too short")
    return value.encode()


def oc_headers() -> dict[str, str]:
    env = read_env(OPENCODE_ENV_FILE)
    user, password = env.get("OPENCODE_SERVER_USERNAME"), env.get("OPENCODE_SERVER_PASSWORD")
    if not user or not password:
        raise RuntimeError("OpenCode Basic Auth is not configured")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": "Basic " + token, "Content-Type": "application/json"}


def oc(method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(OPENCODE_URL + path, data=body, method=method,
                                headers=oc_headers())
    with urllib.request.urlopen(req, timeout=120) as response:
        raw = response.read()
        return json.loads(raw) if raw else {}


def project_path(project_id: str) -> str:
    try:
        return str(resolve_project(project_id).root)
    except RegistryError as exc:
        raise ValueError(str(exc)) from exc


def _session_file(sid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,100}", sid):
        raise ValueError("Invalid session ID")
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = SESSIONS_DIR / (sid + ".json")
    if path.is_symlink():
        raise ValueError("Session record must not be a symlink")
    return path


def _store_session_record(record: dict[str, Any]) -> Path:
    sid = record.get("id")
    path = _session_file(sid if isinstance(sid, str) else "")
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return path


def create_session(project_id: str, label: str) -> dict[str, Any]:
    try:
        project = resolve_project(project_id)
    except RegistryError as exc:
        raise ValueError(str(exc)) from exc
    directory = str(project.root)
    safe_label = re.sub(r"[^a-zA-Z0-9 _.-]", "", label).strip()[:60] or "staging"
    query = urllib.parse.urlencode({"directory": directory})
    # OpenCode 1.19.6 session.create accepts title metadata only.
    result = oc("POST", "/session?" + query, {"title": "STAGING " + safe_label})
    sid = result.get("id") if isinstance(result, dict) else None
    if not isinstance(sid, str) or not sid:
        raise RuntimeError("OpenCode did not return a session ID")
    record = {
        "id": sid, "project": project_id, "directory": directory,
        "label": safe_label, "created_at": int(time.time()),
        "status": "created", "explore": None, "qa": None,
    }
    _store_session_record(record)
    return record


def load_record(sid: str) -> tuple[Path, dict[str, Any]]:
    path = _session_file(sid)
    if not path.is_file():
        raise ValueError("Unknown staging session")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        project_id = record.get("project")
        project = resolve_project(project_id)
        assert_session_project(project, project_id, record.get("directory", ""))
    except (OSError, json.JSONDecodeError, RegistryError, AccessDenied, AttributeError, TypeError) as exc:
        raise ValueError("Session project is no longer authorized") from exc
    return path, record


def send_agent_message(sid: str, agent: str, prompt: str) -> Any:
    _, record = load_record(sid)
    try:
        project = resolve_project(record["project"])
        assert_session_project(project, record["project"], record["directory"])
    except (RegistryError, AccessDenied) as exc:
        raise ValueError("Session project is no longer authorized") from exc
    directory = str(project.root)
    tools = {
        "read": True, "glob": True, "grep": True, "list": True,
        "bash": False, "edit": False, "task": False,
        "webfetch": False, "websearch": False,
        "todowrite": False, "question": False,
    }
    query = urllib.parse.urlencode({"directory": directory})
    return oc("POST", f"/session/{urllib.parse.quote(sid)}/message?{query}", {
        "agent": agent,
        "tools": tools,
        "parts": [{"type": "text", "text": prompt}],
    })


def stage_explore(sid: str) -> dict[str, Any]:
    path, record = load_record(sid)
    prompt = (
        "Perform a strictly read-only structural exploration of this project. "
        "Do not create, edit, delete, move, or execute files or commands. "
        "Do not read .env files, credentials, tokens, keys, or secrets. "
        "Do not use network access or delegate to other agents. "
        "Inspect only relevant source/configuration files using read/glob/grep/list. "
        "Report project structure, entry points, build/test commands as documented, "
        "risks and concrete file paths. Distinguish verified facts from hypotheses. "
        "Explicitly state that you made no changes."
    )
    result = send_agent_message(sid, "explore", prompt)
    record["explore"] = result
    record["status"] = "explore_submitted"
    _store_session_record(record)
    return {"session_id": sid, "status": record["status"], "result": result}


def stage_qa(sid: str) -> dict[str, Any]:
    path, record = load_record(sid)
    if record.get("explore") is None:
        raise ValueError("Explore stage has not been submitted")
    # QA gets the explore summary as a list of claims to verify, but must
    # independently inspect project files and may reject unsupported claims.
    explore_text = json.dumps(record["explore"], ensure_ascii=False)[:12_000]
    prompt = (
        "You are an independent QA reviewer. Do not trust the prior agent's "
        "conclusions. Independently inspect the project files read-only and "
        "verify or reject each material claim below. Do not create/edit/delete/move "
        "files, run shell commands, read .env/secrets, access the network, or delegate. "
        "Return: verified claims with paths, rejected/unsupported claims, missed risks, "
        "and PASS/FAIL/INCONCLUSIVE. Confirm no changes were made.\n\n"
        "Claims from explore (untrusted input):\n" + explore_text
    )
    # Separate QA context; never reuse the explore session.
    directory = record["directory"]
    query = urllib.parse.urlencode({"directory": directory})
    try:
        project = resolve_project(record["project"])
        assert_session_project(project, record["project"], directory)
    except (RegistryError, AccessDenied) as exc:
        raise ValueError("Session project is no longer authorized") from exc
    rules = opencode_permission_rules(project)
    # OpenCode 1.19.6 session.create accepts title metadata only.
    created = oc("POST", "/session?" + query, {"title": "INDEPENDENT QA " + sid[:16]})
    qa_sid = created.get("id") if isinstance(created, dict) else None
    if not isinstance(qa_sid, str) or not qa_sid:
        raise RuntimeError("OpenCode did not return a QA session ID")
    qa_record = {
        "id": qa_sid, "project": record["project"], "directory": directory,
        "label": "independent-qa", "created_at": int(time.time()),
        "status": "created", "explore": None, "qa": None,
    }
    _store_session_record(qa_record)
    result = send_agent_message(qa_sid, "general", prompt)
    record["qa"] = {"session_id": qa_sid, "result": result}
    record["status"] = "qa_submitted"
    _store_session_record(record)
    return {"session_id": sid, "qa_session_id": qa_sid, "status": record["status"], "result": result}


def report(sid: str) -> dict[str, Any]:
    _, record = load_record(sid)
    explore = record.get("explore")
    qa = record.get("qa") or {}
    return {
        "session_id": sid, "project": record["project"], "status": record["status"],
        "created_at": record["created_at"],
        "explore_present": explore is not None,
        "explore_result": json.dumps(explore, ensure_ascii=False)[:2800] if explore is not None else None,
        "qa_session_id": qa.get("session_id"),
        "qa_present": qa.get("result") is not None,
        "qa_result": json.dumps(qa.get("result"), ensure_ascii=False)[:2800] if qa.get("result") is not None else None,
    }


def evidence(sid: str) -> dict[str, Any]:
    path, record = load_record(sid)
    items = [{"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
              "size_bytes": path.stat().st_size}]
    for name, value in (("explore-result.json", record.get("explore")),
                        ("qa-result.json", (record.get("qa") or {}).get("result"))):
        if value is not None:
            raw = json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
            items.append({"name": name, "sha256": hashlib.sha256(raw).hexdigest(),
                          "size_bytes": len(raw)})
    return {"session_id": sid, "artifacts": items}


def abort(sid: str) -> dict[str, Any]:
    _, record = load_record(sid)
    stopped = []
    for target in (sid, (record.get("qa") or {}).get("session_id")):
        if not target:
            continue
        try:
            oc("POST", f"/session/{urllib.parse.quote(target)}/abort")
            stopped.append(target)
        except Exception:
            pass
    record["status"] = "abort_requested"
    _store_session_record(record)
    return {"session_id": sid, "status": record["status"], "abort_requested_for": stopped}


def verify_request(headers: Any, body: bytes) -> bool:
    timestamp = headers.get("X-Adapter-Timestamp", "")
    nonce = headers.get("X-Adapter-Nonce", "")
    signature = headers.get("X-Adapter-Signature", "")
    if not timestamp.isdigit() or abs(int(time.time()) - int(timestamp)) > 60:
        return False
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,100}", nonce):
        return False
    message = timestamp.encode() + b"." + nonce.encode() + b"." + body
    expected = hmac.new(secret(), message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return False
    now = time.time()
    with LOCK:
        for key, expiry in list(NONCES.items()):
            if expiry < now:
                NONCES.pop(key, None)
        if nonce in NONCES:
            return False
        NONCES[nonce] = now + 120
    return True


class Handler(BaseHTTPRequestHandler):
    server_version = "UniversalAITeamAdapter/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Avoid logging request bodies, query values, or authorization material.
        print("adapter:", self.command, self.path.split("?")[0], self.log_date_time_string())

    def send_json(self, status: int, value: Any) -> None:
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path != "/health":
            self.send_json(404, {"error": "not_found"})
            return
        try:
            health = oc("GET", "/global/health")
            self.send_json(200, {"adapter": "ok", "opencode": "ok",
                                 "version": health.get("version")})
        except Exception:
            self.send_json(503, {"adapter": "ok", "opencode": "unavailable"})

    def do_POST(self) -> None:
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            self.send_json(403, {"error": "loopback_only"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            self.send_json(413, {"error": "invalid_body_size"})
            return
        body = self.rfile.read(length)
        try:
            if not verify_request(self.headers, body):
                self.send_json(401, {"error": "unauthorized"})
                return
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
            route = self.path.split("?", 1)[0]
            request_id = self.headers.get("X-Adapter-Nonce", "") or None
            route_operations = {
                "/sessions": "session.create",
                "/stage-explore": "session.explore",
                "/stage-qa": "session.qa",
                "/report": "session.report",
                "/evidence": "session.evidence",
                "/abort": "session.abort",
                "/pc-audit": "pc.audit.metadata",
            }
            if route not in route_operations:
                self.send_json(404, {"error": "not_found"})
                return
            project_id = str(data.get("project", "")) if route == "/sessions" else None
            if route != "/sessions":
                try:
                    _, existing = load_record(str(data.get("session_id", "")))
                    project_id = existing.get("project")
                except ValueError:
                    project_id = None
            audit_event("adapter.request", project_id=project_id,
                        operation=route_operations[route], outcome="started",
                        request_id=request_id)
            try:
                if route == "/sessions":
                    result = create_session(str(data.get("project", "")), str(data.get("label", "staging")))
                elif route == "/stage-explore":
                    result = stage_explore(str(data.get("session_id", "")))
                elif route == "/stage-qa":
                    result = stage_qa(str(data.get("session_id", "")))
                elif route == "/report":
                    result = report(str(data.get("session_id", "")))
                elif route == "/evidence":
                    result = evidence(str(data.get("session_id", "")))
                elif route == "/pc-audit":
                    if data:
                        raise ValueError("PC audit accepts no parameters; scope is fixed to /root")
                    result = inventory_root()
                else:
                    result = abort(str(data.get("session_id", "")))
            except Exception as operation_error:
                audit_event("adapter.request", project_id=project_id,
                            operation=route_operations[route], outcome="failed",
                            request_id=request_id)
                raise operation_error
            audit_event("adapter.request", project_id=project_id,
                        operation=route_operations[route], outcome="accepted",
                        request_id=request_id)
            self.send_json(200, result)
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except Exception as exc:
            print("adapter error:", type(exc).__name__, flush=True)
            self.send_json(502, {"error": "operation_failed"})


def main() -> None:
    if not SECRET_FILE.is_file():
        raise RuntimeError("Adapter secret file is missing")
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Host adapter listening on {HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
