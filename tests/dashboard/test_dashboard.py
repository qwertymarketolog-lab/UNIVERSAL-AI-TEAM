"""Offline/deterministic tests for the read-only UAT Dashboard."""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SERVER_PATH = ROOT / "integrations" / "dashboard" / "server.py"
TELEGRAM_BOT = ROOT / "integrations" / "telegram-bot"
if str(TELEGRAM_BOT) not in sys.path:
    sys.path.insert(0, str(TELEGRAM_BOT))

from task_store import TaskStore


def load_server(name="uat_dashboard_server_under_test"):
    spec = importlib.util.spec_from_file_location(name, SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dashboard = load_server()


def make_project(
    project_id,
    *,
    display_name=None,
    status="registered_unverified",
    verification_status="unverified",
    allowed_paths=None,
    allowed_operations=None,
    execution_enabled=False,
    worktrees=None,
):
    return {
        "schema_version": 1,
        "project_id": project_id,
        "display_name": display_name if display_name is not None else project_id.upper(),
        "purpose": None,
        "owner": None,
        "maintainers": [],
        "environment": "unknown",
        "dependencies": [],
        "runbooks": [],
        "data_classification": "unknown",
        "github": {
            "repository_url": f"https://github.com/example/{project_id}.git",
            "allowed_branches": ["main"],
        },
        "local": {"worktrees": list(worktrees or [])},
        "access": {
            "allowed_paths": list(allowed_paths or []),
            "allowed_operations": list(
                allowed_operations
                if allowed_operations is not None
                else ["read", "list", "glob", "grep"]
            ),
            "execution_enabled": execution_enabled,
        },
        "agents": {
            "lead": {
                "runtime_agent_id": None,
                "model_id": None,
                "state": "not_connected",
            },
            "coder": {
                "runtime_agent_id": None,
                "model_id": None,
                "state": "not_connected",
            },
            "auditor": {
                "runtime_agent_id": None,
                "model_id": None,
                "state": "not_connected",
            },
            "qa": {
                "runtime_agent_id": None,
                "model_id": None,
                "state": "not_connected",
            },
        },
        "models": {"lead": None, "coder": None, "auditor": None, "qa": None},
        "status": status,
        "verification": {
            "status": verification_status,
            "checked_at": "2026-12-17T00:00:00Z",
            "notes": "unit-test fixture",
        },
    }


def make_routing(**overrides):
    data = {
        "version": 1,
        "status": "ACTIVE_POLICY_UNVERIFIED_RUNTIME",
        "paid_models_enabled": False,
        "automatic_paid_fallback": False,
        "levels": {
            "1": {
                "name": "Simple",
                "roles": ["lead", "coder"],
                "reviewer": False,
            },
            "2": {
                "name": "Standard",
                "roles": ["lead", "coder", "qa"],
                "reviewer": True,
            },
        },
        "role_candidates": {
            "lead": ["opencode/deepseek-v4.1-flash-free"],
            "coder": ["opencode/flint-v1.1-free"],
        },
        "team_profiles": {
            "FREE": {
                "lead": "opencode/deepseek-v4.1-flash-free",
                "coder": "opencode/flint-v1.1-free",
            }
        },
        "budget": {
            "status": "DECLARATIVE_SCHEMA_ONLY_NOT_ENFORCED",
            "runtime_enforcement_wired": False,
            "actual_cost": None,
        },
    }
    data.update(overrides)
    return data


class DashboardTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.registry = self.root / "registry"
        self.registry.mkdir()
        self.task_db = self.root / "state" / "tasks.sqlite3"
        self.routing = self.root / "model-routing.json"
        self.routing.write_text(json.dumps(make_routing()), encoding="utf-8")
        self.write_project(make_project("alpha"))
        self._servers = []
        self.addCleanup(self.stop_servers)
        self.start_server()

    def start_server(self, **overrides):
        kwargs = {
            "host": "127.0.0.1",
            "port": 0,
            "registry_path": self.registry,
            "task_db_path": self.task_db,
            "routing_path": self.routing,
        }
        kwargs.update(overrides)
        server = dashboard.create_server(**kwargs)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self._servers.append((server, thread))
        host, port = server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        return server

    def stop_servers(self):
        for server, thread in reversed(self._servers):
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self._servers.clear()

    def request(self, path, method="GET", data=None, headers=None):
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers=headers or {},
        )
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({})
        )
        try:
            with opener.open(request, timeout=5) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def json_request(self, path, method="GET"):
        status, headers, body = self.request(path, method=method)
        return status, headers, json.loads(body.decode("utf-8"))

    def write_project(self, record, *, filename=None, directory=None):
        target_dir = Path(directory) if directory is not None else self.registry
        path = target_dir / (
            filename if filename is not None else f"{record['project_id']}.json"
        )
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def test_non_loopback_hosts_are_rejected(self):
        invalid_hosts = [
            "0.0.0.0",
            "::",
            "192.168.1.10",
            "10.0.0.1",
            "127.0.0.2",
            "example.com",
            "",
            " 127.0.0.1",
        ]
        for host in invalid_hosts:
            with self.subTest(host=host):
                with self.assertRaises(ValueError):
                    dashboard.create_server(
                        host=host,
                        port=0,
                        registry_path=self.registry,
                        task_db_path=self.task_db,
                        routing_path=self.routing,
                    )

        with self.assertRaises(ValueError):
            dashboard.DashboardHTTPServer(
                ("0.0.0.0", 0),
                dashboard.DashboardRequestHandler,
                registry_path=self.registry,
                task_db_path=self.task_db,
                routing_path=self.routing,
            )

        for host in ("127.0.0.1", "localhost", "::1", "LOCALHOST"):
            with self.subTest(valid_host=host):
                self.assertEqual(
                    dashboard.validate_loopback_host(host), host.lower()
                )

    def test_import_does_not_start_server(self):
        with mock.patch(
            "http.server.ThreadingHTTPServer.__init__",
            side_effect=AssertionError("server bound during import"),
        ) as init_mock, mock.patch(
            "socketserver.BaseServer.serve_forever",
            side_effect=AssertionError("server served during import"),
        ) as serve_mock:
            module = load_server("uat_dashboard_import_probe")
        self.assertFalse(init_mock.called)
        self.assertFalse(serve_mock.called)
        self.assertTrue(callable(module.create_server))
        self.assertTrue(callable(module.main))

    def test_health_and_status_contract(self):
        status_code, headers, body = self.request("/health")
        self.assertEqual(status_code, 200)
        self.assertEqual(
            headers.get("Content-Type"), "application/json; charset=utf-8"
        )
        health = json.loads(body.decode("utf-8"))
        self.assertEqual(health["status"], "ok")
        self.assertTrue(health["read_only"])
        self.assertTrue(health["loopback_only"])
        self.assertFalse(health["execution_enabled"])
        self.assertEqual(health["runtime_verification"], "UNKNOWN")

        status_code, headers, body = self.request("/api/status")
        self.assertEqual(status_code, 200)
        status = json.loads(body.decode("utf-8"))
        self.assertTrue(status["read_only"])
        self.assertTrue(status["loopback_only"])
        self.assertFalse(status["execution_enabled"])
        self.assertIn(
            "PRODUCTION EXECUTION DISABLED", status["execution_status"]
        )
        self.assertEqual(status["runtime_verification"], "UNKNOWN")
        self.assertEqual(status["counts"]["projects"], 1)
        self.assertEqual(status["counts"]["tasks"], 0)
        self.assertEqual(status["cost"]["status"], "UNKNOWN")
        self.assertNotIn("amount", status["cost"])
        self.assertEqual(status["sources"]["tasks"], "missing")

    def test_projects_registry_safety_and_fields(self):
        beta = make_project(
            "beta",
            display_name="Beta",
            allowed_paths=["src/**", "docs/**"],
            allowed_operations=["read", "list"],
            worktrees=[
                {
                    "path": "/tmp/beta",
                    "state": "verified",
                    "evidence": "unit-test fixture",
                },
                {
                    "path": "/tmp/beta-unverified",
                    "state": "reported_unverified",
                    "evidence": "unit-test fixture",
                },
            ],
        )
        self.write_project(beta)
        self.write_project(make_project("gamma", execution_enabled=True))
        (self.registry / "README.md").write_text(
            "# ignored non-json\n", encoding="utf-8"
        )
        (self.registry / "broken.json").write_text(
            "{not valid json", encoding="utf-8"
        )
        (self.registry / "dir.json").mkdir()

        outside = self.root / "outside.json"
        outside.write_text(
            json.dumps(make_project("evil")), encoding="utf-8"
        )
        os.symlink(outside, self.registry / "linked.json")

        status_code, headers, body = self.request("/api/projects")
        self.assertEqual(status_code, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["read_only"])
        projects = {item["project_id"]: item for item in payload["projects"]}
        self.assertIn("alpha", projects)
        self.assertIn("beta", projects)
        self.assertIn("gamma", projects)
        self.assertNotIn("evil", projects)

        beta_payload = projects["beta"]
        self.assertEqual(beta_payload["display_name"], "Beta")
        self.assertEqual(beta_payload["allowed_paths_count"], 2)
        self.assertEqual(beta_payload["allowed_operations"], ["read", "list"])
        self.assertEqual(
            beta_payload["verified_worktree_paths"], ["/tmp/beta"]
        )
        self.assertEqual(
            beta_payload["verification"]["status"], "unverified"
        )
        self.assertFalse(beta_payload["execution_enabled"])
        self.assertFalse(projects["gamma"]["execution_enabled"])

        error_pairs = {
            (item["file"], item["reason"]) for item in payload["errors"]
        }
        self.assertIn(
            ("broken.json", "invalid_json_or_unreadable"), error_pairs
        )
        self.assertIn(("dir.json", "not_regular_file"), error_pairs)
        self.assertIn(("linked.json", "symlink_skipped"), error_pairs)
        self.assertIn(
            ("gamma.json", "execution_enabled_not_permitted"), error_pairs
        )
        self.assertFalse(
            any(item["file"] == "README.md" for item in payload["errors"])
        )

    def test_tasks_readonly_limit_and_redaction(self):
        store = TaskStore(self.task_db)
        task_ids = [
            store.create(1, 2, "/workspace/alpha", "PROMPT_SECRET_DO_NOT_LEAK")
            for _ in range(3)
        ]
        store.update(
            task_ids[0],
            status="DONE",
            session_id="ses-1",
            response="RESPONSE_SECRET_DO_NOT_LEAK",
        )
        store.update(
            task_ids[1],
            status="FAILED",
            error=(
                "Authorization: Bearer super-secret-token-1234567890 "
                "Authorization: Basic dXNlcjpwYXNz "
                "token=abc123 sk-abcdef1234567890"
            ),
        )
        store.update(task_ids[2], status="FAILED", error="x" * 500)

        conn = sqlite3.connect(self.task_db)
        try:
            for index, task_id in enumerate(task_ids):
                stamp = f"2026-12-17T00:00:0{index}Z"
                conn.execute(
                    "UPDATE tasks SET created_at = ?, updated_at = ? "
                    "WHERE task_id = ?",
                    (stamp, stamp, task_id),
                )
            conn.commit()
        finally:
            conn.close()

        before_bytes = self.task_db.read_bytes()
        before_stat = self.task_db.stat()
        before_entries = sorted(
            item.name for item in self.task_db.parent.iterdir()
        )

        status_code, headers, body = self.request("/api/tasks")
        self.assertEqual(status_code, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["limit"], 20)
        self.assertEqual(payload["count"], 3)
        self.assertEqual(payload["total"], 3)
        self.assertEqual(
            [task["task_id"] for task in payload["tasks"]],
            [task_ids[2], task_ids[1], task_ids[0]],
        )
        required_keys = {
            "task_id",
            "status",
            "project_dir",
            "session_id",
            "created_at",
            "updated_at",
            "has_error",
            "error_summary",
        }
        for task in payload["tasks"]:
            self.assertEqual(set(task.keys()), required_keys)
            self.assertNotIn("prompt", task)
            self.assertNotIn("response", task)

        raw_text = body.decode("utf-8")
        for secret in (
            "PROMPT_SECRET_DO_NOT_LEAK",
            "RESPONSE_SECRET_DO_NOT_LEAK",
            "super-secret-token",
            "dXNlcjpwYXNz",
            "abc123",
            "sk-abcdef",
        ):
            self.assertNotIn(secret, raw_text)

        failed_task = payload["tasks"][1]
        self.assertTrue(failed_task["has_error"])
        self.assertIn("[REDACTED]", failed_task["error_summary"])
        self.assertLessEqual(len(failed_task["error_summary"]), 200)
        long_error_task = payload["tasks"][0]
        self.assertTrue(long_error_task["has_error"])
        self.assertLessEqual(len(long_error_task["error_summary"]), 200)
        self.assertTrue(long_error_task["error_summary"].endswith("..."))
        self.assertFalse(payload["tasks"][2]["has_error"])
        self.assertIsNone(payload["tasks"][2]["error_summary"])

        status_code, headers, body = self.request("/api/tasks?limit=2")
        limited = json.loads(body.decode("utf-8"))
        self.assertEqual(status_code, 200)
        self.assertEqual(limited["limit"], 2)
        self.assertEqual(limited["count"], 2)
        self.assertEqual(
            [task["task_id"] for task in limited["tasks"]],
            [task_ids[2], task_ids[1]],
        )

        _, _, body = self.request("/api/tasks?limit=9999")
        self.assertEqual(json.loads(body.decode("utf-8"))["limit"], 100)
        _, _, body = self.request("/api/tasks?limit=0")
        clamped_zero = json.loads(body.decode("utf-8"))
        self.assertEqual(clamped_zero["limit"], 1)
        self.assertEqual(len(clamped_zero["tasks"]), 1)
        _, _, body = self.request("/api/tasks?limit=-5")
        self.assertEqual(json.loads(body.decode("utf-8"))["limit"], 1)
        _, _, body = self.request("/api/tasks?limit=abc")
        self.assertEqual(json.loads(body.decode("utf-8"))["limit"], 20)

        _, _, body = self.request("/api/status")
        status = json.loads(body.decode("utf-8"))
        self.assertEqual(status["counts"]["tasks"], 3)
        self.assertEqual(status["sources"]["tasks"], "ok")

        self.assertEqual(self.task_db.read_bytes(), before_bytes)
        after_stat = self.task_db.stat()
        self.assertEqual(after_stat.st_mtime_ns, before_stat.st_mtime_ns)
        self.assertEqual(after_stat.st_size, before_stat.st_size)
        self.assertEqual(
            sorted(item.name for item in self.task_db.parent.iterdir()),
            before_entries,
        )

    def test_missing_or_empty_task_database_is_safe_and_not_created(self):
        status_code, headers, body = self.request("/api/tasks")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(status_code, 200)
        self.assertEqual(payload["status"], "missing")
        self.assertEqual(payload["tasks"], [])
        self.assertEqual(payload["total"], 0)
        self.assertFalse(self.task_db.exists())
        self.assertFalse(self.task_db.parent.exists())

        self.task_db.parent.mkdir(parents=True, exist_ok=True)
        sqlite3.connect(self.task_db).close()
        status_code, headers, body = self.request("/api/tasks")
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(status_code, 200)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["error"], "tasks_table_unavailable")
        self.assertEqual(payload["tasks"], [])

        _, _, body = self.request("/api/status")
        status = json.loads(body.decode("utf-8"))
        self.assertEqual(status["counts"]["tasks"], 0)
        self.assertEqual(status["sources"]["tasks"], "unavailable")

    def test_routing_policy_flags_budget_and_invalid_config(self):
        status_code, headers, body = self.request("/api/routing")
        self.assertEqual(status_code, 200)
        routing = json.loads(body.decode("utf-8"))
        self.assertEqual(routing["status"], "ok")
        self.assertTrue(routing["read_only"])
        self.assertFalse(routing["execution_enabled"])
        self.assertFalse(routing["paid_models_enabled"])
        self.assertFalse(routing["automatic_paid_fallback"])
        self.assertEqual(routing["runtime_verification"], "UNKNOWN")
        self.assertEqual(
            [level["level"] for level in routing["levels"]], ["1", "2"]
        )
        self.assertEqual(
            routing["role_candidates"]["lead"],
            ["opencode/deepseek-v4.1-flash-free"],
        )
        self.assertIn("FREE", routing["team_profiles"])
        self.assertEqual(
            routing["budget"]["status"],
            "DECLARATIVE_SCHEMA_ONLY_NOT_ENFORCED",
        )
        self.assertFalse(routing["budget"]["runtime_enforcement_wired"])
        self.assertEqual(routing["budget"]["actual_cost"], "UNKNOWN")

        before_policy = self.routing.read_bytes()
        self.routing.write_text(
            json.dumps(
                make_routing(
                    paid_models_enabled=True,
                    automatic_paid_fallback=True,
                )
            ),
            encoding="utf-8",
        )
        _, _, body = self.request("/api/routing")
        reflected = json.loads(body.decode("utf-8"))
        self.assertTrue(reflected["paid_models_enabled"])
        self.assertTrue(reflected["automatic_paid_fallback"])
        self.assertEqual(reflected["runtime_verification"], "UNKNOWN")

        self.routing.write_text("{broken", encoding="utf-8")
        status_code, headers, body = self.request("/api/routing")
        invalid = json.loads(body.decode("utf-8"))
        self.assertEqual(status_code, 200)
        self.assertEqual(invalid["status"], "invalid")
        self.assertEqual(invalid["error"], "routing_config_invalid")
        self.assertFalse(invalid["paid_models_enabled"])
        self.assertFalse(invalid["automatic_paid_fallback"])
        self.assertEqual(invalid["runtime_verification"], "UNKNOWN")
        self.assertEqual(invalid["levels"], [])

        self.routing.unlink()
        _, _, body = self.request("/api/routing")
        missing = json.loads(body.decode("utf-8"))
        self.assertEqual(missing["status"], "missing")
        self.assertEqual(missing["error"], "routing_config_missing")

        real_config = dashboard.load_routing(
            ROOT / "config" / "model-routing.json"
        )
        self.assertEqual(real_config["status"], "ok")
        self.assertFalse(real_config["paid_models_enabled"])
        self.assertFalse(real_config["automatic_paid_fallback"])
        self.assertEqual(real_config["runtime_verification"], "UNKNOWN")
        self.assertGreater(len(real_config["levels"]), 0)
        self.assertGreater(len(real_config["team_profiles"]), 0)
        self.assertNotEqual(before_policy, b"")

    def test_methods_unknown_paths_and_head(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                status_code, headers, body = self.request(
                    "/api/status", method=method
                )
                self.assertEqual(status_code, 405)
                self.assertEqual(headers.get("Allow"), "GET, HEAD")
                payload = json.loads(body.decode("utf-8"))
                self.assertEqual(
                    payload["error"]["code"], "method_not_allowed"
                )
                self.assertNotIn(b"Traceback", body)

        for path in ("/unknown", "/api/unknown", "/etc/passwd", "/api/tasks/1"):
            with self.subTest(path=path):
                status_code, headers, body = self.request(path)
                self.assertEqual(status_code, 404)
                payload = json.loads(body.decode("utf-8"))
                self.assertEqual(payload["error"]["code"], "not_found")
                self.assertNotIn(b"Traceback", body)

        status_code, headers, body = self.request("/health", method="HEAD")
        self.assertEqual(status_code, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers.get("Content-Length", "0")), 0)

    def test_security_headers_on_all_responses(self):
        for path in (
            "/",
            "/health",
            "/api/status",
            "/api/projects",
            "/api/tasks",
            "/api/routing",
            "/missing",
        ):
            with self.subTest(path=path):
                status_code, headers, body = self.request(path)
                self.assertIn(status_code, (200, 404))
                csp = headers.get("Content-Security-Policy", "")
                self.assertIn("default-src 'none'", csp)
                self.assertIn("style-src 'unsafe-inline'", csp)
                self.assertIn("base-uri 'none'", csp)
                self.assertIn("frame-ancestors 'none'", csp)
                self.assertNotIn("http://", csp)
                self.assertNotIn("https://", csp)
                self.assertEqual(
                    headers.get("X-Content-Type-Options"), "nosniff"
                )
                self.assertEqual(
                    headers.get("Referrer-Policy"), "no-referrer"
                )
                self.assertEqual(headers.get("Cache-Control"), "no-store")

        status_code, headers, body = self.request(
            "/api/status", method="POST"
        )
        self.assertEqual(status_code, 405)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_html_branding_sections_escaping_and_no_external_assets(self):
        self.write_project(
            make_project(
                "xss-proj",
                display_name="<script>alert('xss-project')</script>",
            )
        )
        self.routing.write_text(
            json.dumps(
                make_routing(
                    status="<b>policy</b>",
                    levels={
                        "1": {
                            "name": "<script>alert('xss-level')</script>",
                            "roles": [
                                "<script>alert('xss-role')</script>"
                            ],
                            "reviewer": True,
                        }
                    },
                    role_candidates={
                        "lead": ["<script>alert('xss-model')</script>"]
                    },
                    team_profiles={
                        "FREE": {
                            "lead": "<script>alert('xss-profile')</script>"
                        }
                    },
                    budget={
                        "status": "<script>alert('xss-budget')</script>",
                        "runtime_enforcement_wired": False,
                    },
                )
            ),
            encoding="utf-8",
        )
        store = TaskStore(self.task_db)
        task_id = store.create(
            1, 2, "/workspace/xss", "PROMPT_HTML_SECRET_DO_NOT_LEAK"
        )
        store.update(
            task_id,
            status="FAILED",
            response="RESPONSE_HTML_SECRET_DO_NOT_LEAK",
            error="<img src=x onerror=alert(1)>",
        )

        status_code, headers, body = self.request("/")
        self.assertEqual(status_code, 200)
        self.assertEqual(
            headers.get("Content-Type"), "text/html; charset=utf-8"
        )
        page = body.decode("utf-8")

        for raw in (
            "<script>alert('xss-project')</script>",
            "<script>alert('xss-level')</script>",
            "<script>alert('xss-role')</script>",
            "<script>alert('xss-model')</script>",
            "<script>alert('xss-profile')</script>",
            "<script>alert('xss-budget')</script>",
            "<img src=x onerror=alert(1)>",
            "PROMPT_HTML_SECRET_DO_NOT_LEAK",
            "RESPONSE_HTML_SECRET_DO_NOT_LEAK",
        ):
            self.assertNotIn(raw, page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&lt;img", page)
        self.assertNotIn("<script", page.lower())
        self.assertNotIn("<img", page.lower())
        self.assertNotIn("<link", page.lower())
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("@import", page)

        for badge in (
            "READ-ONLY",
            "LOOPBACK ONLY",
            "PRODUCTION EXECUTION DISABLED",
            "COST: UNKNOWN",
        ):
            self.assertIn(badge, page)
        for section in ("Проекты", "Задачи", "Маршрутизация", "Статус"):
            self.assertIn(section, page)

    def test_html_empty_states(self):
        empty_registry = self.root / "empty-registry"
        empty_registry.mkdir()
        missing_db = self.root / "missing" / "tasks.sqlite3"
        missing_routing = self.root / "missing-routing.json"
        self.start_server(
            registry_path=empty_registry,
            task_db_path=missing_db,
            routing_path=missing_routing,
        )

        status_code, headers, body = self.request("/")
        self.assertEqual(status_code, 200)
        page = body.decode("utf-8")
        self.assertIn("Проекты не найдены", page)
        self.assertIn("Задачи не найдены", page)
        self.assertIn("Конфигурация маршрутизации недоступна", page)
        self.assertFalse(missing_db.exists())
        self.assertFalse(missing_db.parent.exists())
        self.assertFalse(missing_routing.exists())

    def test_env_configuration_and_invalid_values(self):
        env = {
            "UAT_DASHBOARD_HOST": "127.0.0.1",
            "UAT_DASHBOARD_PORT": "0",
            "UAT_REGISTRY_PATH": str(self.registry),
            "TASK_DB_PATH": str(self.task_db),
            "UAT_MODEL_ROUTING_PATH": str(self.routing),
        }
        with mock.patch.dict(os.environ, env, clear=False):
            server = dashboard.create_server()
            try:
                self.assertEqual(server.host, "127.0.0.1")
                self.assertEqual(server.app.registry_path, self.registry)
                self.assertEqual(server.app.task_db_path, self.task_db)
                self.assertEqual(server.app.routing_path, self.routing)
                self.assertNotEqual(server.server_address[1], 0)
            finally:
                server.server_close()

        with mock.patch.dict(
            os.environ, {"UAT_DASHBOARD_PORT": "not-a-port"}, clear=False
        ):
            with self.assertRaises(ValueError):
                dashboard.create_server(
                    host="127.0.0.1",
                    registry_path=self.registry,
                    task_db_path=self.task_db,
                    routing_path=self.routing,
                )

        with mock.patch.dict(
            os.environ, {"UAT_DASHBOARD_HOST": "0.0.0.0"}, clear=False
        ):
            with self.assertRaises(ValueError):
                dashboard.create_server(
                    port=0,
                    registry_path=self.registry,
                    task_db_path=self.task_db,
                    routing_path=self.routing,
                )


if __name__ == "__main__":
    unittest.main()
