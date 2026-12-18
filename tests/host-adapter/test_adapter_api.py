from __future__ import annotations
import hashlib
import hmac
import io
import json
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "host-adapter"))
import adapter


class AdapterOpenCodeApiTests(unittest.TestCase):
    def test_create_session_sends_only_supported_session_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            project=SimpleNamespace(root=root)
            with patch.object(adapter,"resolve_project",return_value=project), \
                 patch.object(adapter,"oc",return_value={"id":"ses_1234567890"}) as call, \
                 patch.object(adapter,"SESSIONS_DIR",root/"sessions"):
                record=adapter.create_session("alpha","test")
            args,kwargs=call.call_args
            self.assertEqual(args[0],"POST")
            self.assertIn("/session?",args[1])
            self.assertEqual(args[2],{"title":"STAGING test"})
            self.assertNotIn("agent",args[2])
            self.assertNotIn("permission",args[2])
            self.assertEqual(record["id"],"ses_1234567890")

    def test_abort_all_success_is_truthful(self):
        sid = "ses_alpha"
        record = {"id": sid, "status": "created", "qa": {"session_id": "ses_qa"}}
        with patch.object(adapter, "load_record", return_value=(Path("unused"), record)), \
             patch.object(adapter, "_store_session_record") as store, \
             patch.object(adapter, "oc", return_value={}) as oc:
            result = adapter.abort(sid)
        self.assertEqual(result["status"], "abort_requested")
        self.assertEqual(result["abort_requested_for"], [sid, "ses_qa"])
        self.assertEqual(result["abort_failed_for"], [])
        self.assertEqual(result["abort_failed_errors"], {})
        self.assertEqual(oc.call_count, 2)
        self.assertEqual(record["status"], "abort_requested")
        self.assertEqual(store.call_count, 1)

    def test_abort_partial_failure_records_only_error_type(self):
        sid = "ses_alpha"
        record = {"id": sid, "status": "created", "qa": {"session_id": "ses_qa"}}

        def fake_oc(method, path, payload=None):
            if "ses_qa" in path:
                raise RuntimeError("SECRET_RESPONSE_BODY")
            return {}

        with patch.object(adapter, "load_record", return_value=(Path("unused"), record)), \
             patch.object(adapter, "_store_session_record") as store, \
             patch.object(adapter, "oc", side_effect=fake_oc):
            result = adapter.abort(sid)
        self.assertEqual(result["status"], "abort_partial")
        self.assertEqual(result["abort_requested_for"], [sid])
        self.assertEqual(result["abort_failed_for"], ["ses_qa"])
        self.assertEqual(result["abort_failed_errors"], {"ses_qa": "RuntimeError"})
        self.assertEqual(record["status"], "abort_partial")
        stored_record = store.call_args.args[0]
        self.assertNotIn("SECRET_RESPONSE_BODY", json.dumps(result))
        self.assertNotIn("SECRET_RESPONSE_BODY", json.dumps(stored_record))

    def test_abort_all_failures_are_truthful(self):
        sid = "ses_alpha"
        record = {"id": sid, "status": "created", "qa": {"session_id": "ses_qa"}}

        def fake_oc(method, path, payload=None):
            raise KeyError("SECRET_MESSAGE")

        with patch.object(adapter, "load_record", return_value=(Path("unused"), record)), \
             patch.object(adapter, "_store_session_record") as store, \
             patch.object(adapter, "oc", side_effect=fake_oc):
            result = adapter.abort(sid)
        self.assertEqual(result["status"], "abort_failed")
        self.assertEqual(result["abort_requested_for"], [])
        self.assertEqual(result["abort_failed_for"], [sid, "ses_qa"])
        self.assertEqual(
            result["abort_failed_errors"],
            {sid: "KeyError", "ses_qa": "KeyError"},
        )
        self.assertEqual(record["status"], "abort_failed")
        self.assertEqual(store.call_count, 1)
        self.assertNotIn("SECRET_MESSAGE", json.dumps(result))


class AdapterRuntimeSanitizerTests(unittest.TestCase):
    def test_health_sanitizer_keeps_only_string_version(self):
        self.assertEqual(
            adapter.sanitize_runtime_health({
                "healthy": True,
                "version": "1.19.6",
                "apiKey": "SECRET_KEY",
            }),
            {"version": "1.19.6"},
        )
        self.assertEqual(adapter.sanitize_runtime_health({"version": 123}), {})
        self.assertEqual(adapter.sanitize_runtime_health(["SECRET"]), {})
        self.assertEqual(adapter.sanitize_runtime_health(None), {})

    def test_projects_sanitizer_drops_secret_fields_and_tolerates_non_list(self):
        result = adapter.sanitize_runtime_projects([
            {
                "id": "alpha",
                "worktree": "/work/alpha",
                "token": "SECRET_TOKEN",
                "password": "SECRET_PASSWORD",
                "options": {"apiKey": "SECRET_OPTION"},
            },
            {"id": "only-id", "secret": "SECRET_OTHER"},
            {"secret": "SECRET_NONE"},
            "not-a-dict",
        ])
        self.assertEqual(
            result,
            [{"id": "alpha", "worktree": "/work/alpha"}, {"id": "only-id"}],
        )
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(adapter.sanitize_runtime_projects({"id": "x"}), [])
        self.assertEqual(adapter.sanitize_runtime_projects(None), [])

    def test_models_sanitizer_drops_provider_config_options_and_keys(self):
        payload = {
            "all": [
                {
                    "id": "opencode",
                    "name": "OpenCode",
                    "apiKey": "SECRET_PROVIDER_KEY",
                    "options": {"password": "SECRET_OPTION"},
                    "config": {"token": "SECRET_CONFIG"},
                    "models": {
                        "m1": {
                            "status": "active",
                            "apiKey": "SECRET_MODEL_KEY",
                            "options": {"password": "SECRET_MODEL_OPTION"},
                        },
                        "m2": {"status": "disabled"},
                    },
                },
                "not-a-provider",
            ],
            "default": "m1",
            "connected": ["SECRET_CONNECTED"],
        }
        result = adapter.sanitize_runtime_models(payload)
        self.assertEqual(
            result,
            {
                "all": [
                    {
                        "id": "opencode",
                        "name": "OpenCode",
                        "models": {
                            "m1": {"status": "active"},
                            "m2": {"status": "disabled"},
                        },
                    }
                ]
            },
        )
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(adapter.sanitize_runtime_models({"all": "bad"}), {"all": []})
        self.assertEqual(adapter.sanitize_runtime_models(None), {"all": []})

    def test_agents_sanitizer_keeps_only_safe_fields(self):
        payload = [
            {
                "name": "lead",
                "mode": "primary",
                "description": "Lead agent",
                "model": {
                    "providerID": "opencode",
                    "modelID": "free-model",
                    "apiKey": "SECRET_MODEL_KEY",
                },
                "token": "SECRET_AGENT_TOKEN",
                "prompt": "SECRET_PROMPT",
            },
            {"name": "nameless", "secret": "SECRET"},
            "not-an-agent",
        ]
        result = adapter.sanitize_runtime_agents(payload)
        self.assertEqual(
            result,
            [
                {
                    "name": "lead",
                    "mode": "primary",
                    "description": "Lead agent",
                    "model": {
                        "providerID": "opencode",
                        "modelID": "free-model",
                    },
                },
                {"name": "nameless"},
            ],
        )
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(adapter.sanitize_runtime_agents(None), [])

    def test_sessions_sanitizer_limits_to_50_and_drops_secrets(self):
        payload = [
            {
                "id": f"ses_{index}",
                "title": f"Title {index}",
                "token": f"SECRET_{index}",
                "messages": ["SECRET_MESSAGE"],
            }
            for index in range(60)
        ]
        result = adapter.sanitize_runtime_sessions(payload)
        self.assertEqual(len(result), 50)
        self.assertEqual(result[0], {"id": "ses_0", "title": "Title 0"})
        self.assertEqual(result[-1], {"id": "ses_49", "title": "Title 49"})
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(adapter.sanitize_runtime_sessions(None), [])


class _FakeHandler(adapter.Handler):
    def __init__(self, path, body, headers, client_address=("127.0.0.1", 43210)):
        self.path = path
        self.command = "POST"
        self.headers = headers
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.client_address = client_address
        self.responses = []

    def send_json(self, status, value):
        self.responses.append((status, value))


def _signed_headers(body, secret_bytes=b"s" * 32):
    timestamp = str(int(time.time()))
    nonce = uuid.uuid4().hex[:24]
    message = timestamp.encode() + b"." + nonce.encode() + b"." + body
    signature = hmac.new(secret_bytes, message, hashlib.sha256).hexdigest()
    return {
        "Content-Length": str(len(body)),
        "X-Adapter-Timestamp": timestamp,
        "X-Adapter-Nonce": nonce,
        "X-Adapter-Signature": signature,
    }


class AdapterRuntimeRouteTests(unittest.TestCase):
    def test_route_operations_include_runtime_routes(self):
        expected = {
            "/runtime-health": "runtime.health",
            "/runtime-projects": "runtime.projects",
            "/runtime-models": "runtime.models",
            "/runtime-agents": "runtime.agents",
            "/runtime-sessions": "runtime.sessions",
        }
        for route, operation in expected.items():
            self.assertEqual(adapter.ROUTE_OPERATIONS[route], operation)
            self.assertIn(route, adapter.RUNTIME_ROUTES)

    def test_runtime_routes_dispatch_through_handler_with_hmac(self):
        secret_bytes = b"s" * 32
        body = b"{}"
        payloads = {
            "/global/health": {"version": "1.19.6", "apiKey": "SECRET_HEALTH"},
            "/project": [{"id": "alpha", "worktree": "/work", "token": "SECRET"}],
            "/provider": {
                "all": [{
                    "id": "opencode",
                    "name": "OpenCode",
                    "apiKey": "SECRET",
                    "models": {"m1": {"status": "active", "token": "SECRET"}},
                }]
            },
            "/agent": [{
                "name": "lead",
                "mode": "primary",
                "description": "Lead",
                "model": {"providerID": "p", "modelID": "m", "apiKey": "SECRET"},
                "token": "SECRET",
            }],
            "/session": [{"id": "ses_1", "title": "Stage", "token": "SECRET"}],
        }
        cases = [
            ("/runtime-health", {"version": "1.19.6"}),
            ("/runtime-projects", [{"id": "alpha", "worktree": "/work"}]),
            ("/runtime-models", {
                "all": [{
                    "id": "opencode",
                    "name": "OpenCode",
                    "models": {"m1": {"status": "active"}},
                }]
            }),
            ("/runtime-agents", [{
                "name": "lead",
                "mode": "primary",
                "description": "Lead",
                "model": {"providerID": "p", "modelID": "m"},
            }]),
            ("/runtime-sessions", [{"id": "ses_1", "title": "Stage"}]),
        ]
        for route, expected_payload in cases:
            with self.subTest(route=route):
                headers = _signed_headers(body, secret_bytes)
                handler = _FakeHandler(route, body, headers)
                with patch.object(adapter, "secret", return_value=secret_bytes), \
                     patch.object(adapter, "audit_event") as audit, \
                     patch.object(adapter, "oc", side_effect=lambda method, path: payloads[path]) as oc:
                    handler.do_POST()
                self.assertEqual(handler.responses, [(200, expected_payload)])
                self.assertEqual(oc.call_args.args[0], "GET")
                self.assertNotIn("SECRET", json.dumps(handler.responses))
                audit_operations = [
                    call.kwargs.get("operation") for call in audit.call_args_list
                ]
                self.assertIn(adapter.ROUTE_OPERATIONS[route], audit_operations)
                for call in audit.call_args_list:
                    self.assertNotIn("payload", call.kwargs)

    def test_runtime_route_requires_hmac_and_loopback(self):
        body = b"{}"
        with patch.object(adapter, "audit_event"), \
             patch.object(adapter, "oc", return_value={"version": "1.19.6"}) as oc:
            handler = _FakeHandler(
                "/runtime-health", body, {"Content-Length": str(len(body))}
            )
            handler.do_POST()
            self.assertEqual(handler.responses[0][0], 401)
            self.assertEqual(oc.call_count, 0)

            secret_bytes = b"s" * 32
            headers = _signed_headers(body, secret_bytes)
            outside = _FakeHandler(
                "/runtime-health", body, headers, client_address=("10.0.0.5", 1234)
            )
            outside.do_POST()
            self.assertEqual(outside.responses[0][0], 403)
            self.assertEqual(oc.call_count, 0)

    def test_runtime_route_opencode_error_is_safe_502(self):
        secret_bytes = b"s" * 32
        body = b"{}"
        headers = _signed_headers(body, secret_bytes)
        handler = _FakeHandler("/runtime-health", body, headers)
        with patch.object(adapter, "secret", return_value=secret_bytes), \
             patch.object(adapter, "audit_event"), \
             patch.object(adapter, "oc", side_effect=RuntimeError("SECRET_BODY")):
            handler.do_POST()
        self.assertEqual(handler.responses, [(502, {"error": "operation_failed"})])
        self.assertNotIn("SECRET_BODY", json.dumps(handler.responses))


if __name__ == "__main__":
    unittest.main()
