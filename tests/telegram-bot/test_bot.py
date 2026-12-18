import copy
import hashlib
import hmac
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TELEGRAM_BOT = ROOT / "integrations" / "telegram-bot"
for _path in (str(ROOT), str(TELEGRAM_BOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

_TMP = tempfile.TemporaryDirectory()
_TMP_ROOT = Path(_TMP.name).resolve()
_REGISTRY = _TMP_ROOT / "registry"
_REGISTRY.mkdir()
_PROJECT = _TMP_ROOT / "alpha"
_PROJECT.mkdir()


def _record(project_id, worktree_path=None, *, status="active_verified",
            verification_status="verified"):
    worktrees = (
        []
        if worktree_path is None
        else [{"path": str(worktree_path), "state": "verified", "evidence": "test"}]
    )
    return {
        "schema_version": 1,
        "project_id": project_id,
        "display_name": project_id.upper(),
        "github": {
            "repository_url": f"https://github.com/example/{project_id}.git",
            "allowed_branches": ["main"],
        },
        "local": {"worktrees": worktrees},
        "access": {
            "allowed_paths": ["src/**"],
            "allowed_operations": ["read", "list", "glob", "grep"],
            "execution_enabled": False,
        },
        "status": status,
        "verification": {
            "status": verification_status,
            "checked_at": "2026-12-17T00:00:00Z",
            "notes": "unit-test fixture",
        },
    }


(_REGISTRY / "alpha.json").write_text(
    json.dumps(_record("alpha", _PROJECT)), encoding="utf-8"
)
(_REGISTRY / "beta.json").write_text(
    json.dumps(_record(
        "beta", None, status="registered_unverified", verification_status="unverified"
    )),
    encoding="utf-8",
)

os.environ["RUSTURISTO_TELEGRAM_ENV"] = str(_TMP_ROOT / "missing-telegram.env")
os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
os.environ["ALLOWED_USER_IDS"] = "100"
os.environ["ALLOWED_CHAT_IDS"] = "200"
os.environ["TASK_DB_PATH"] = str(_TMP_ROOT / "tasks.sqlite3")
os.environ["UAT_REGISTRY_PATH"] = str(_REGISTRY)
os.environ["UAT_ALLOWED_PATHS"] = ""
os.environ["UAT_EXECUTION_ENABLED"] = "false"
os.environ["UAT_STRICT_CONTAINMENT"] = "true"
os.environ["ADAPTER_ENV_FILE"] = str(_TMP_ROOT / "missing-adapter.env")
os.environ["ADAPTER_SECRET"] = "x" * 32
os.environ["ADAPTER_URL"] = "http://127.0.0.1:1"

import bot  # noqa: E402
from integrations.shared.execution_contracts import AuthorizationError  # noqa: E402

_REAL_ADAPTER_REQUEST = bot.adapter_request


class BotMigrationTests(unittest.TestCase):
    def setUp(self):
        bot.ACTIVE_PROJECTS.clear()
        bot.PANEL_INPUT.clear()
        bot.PANEL_STACKS.clear()
        bot.PANEL_TOKENS.clear()
        self.sent = []
        self.adapter_calls = []
        self.runtime_responses = {
            "/runtime-health": {"version": "1.19.6"},
            "/runtime-projects": [{"id": "alpha", "worktree": str(_PROJECT)}],
            "/runtime-models": {
                "all": [{
                    "id": "opencode",
                    "name": "OpenCode",
                    "models": {"m1": {"status": "active"}},
                }]
            },
            "/runtime-agents": [{
                "name": "lead", "mode": "primary", "description": "Lead",
            }],
            "/runtime-sessions": [{"id": "ses_1", "title": "Existing"}],
        }

        def fake_adapter(route, payload=None):
            self.adapter_calls.append((route, payload))
            if route == "/sessions":
                return {"id": "ses_created"}
            if route in self.runtime_responses:
                return copy.deepcopy(self.runtime_responses[route])
            raise AssertionError(f"unexpected adapter route: {route}")

        send_patch = patch.object(
            bot, "send", side_effect=lambda chat_id, text: self.sent.append((chat_id, text))
        )
        adapter_patch = patch.object(bot, "adapter_request", side_effect=fake_adapter)
        for patcher in (send_patch, adapter_patch):
            self.addCleanup(patcher.stop)
            patcher.start()

    @staticmethod
    def message(text, *, user_id=100, chat_id=200, chat_type="private"):
        return {
            "message_id": 1,
            "from": {"id": user_id},
            "chat": {"id": chat_id, "type": chat_type},
            "text": text,
        }

    def combined_sent(self):
        return "\n".join(text for _, text in self.sent)

    def test_no_direct_opencode_client_remains(self):
        for name in (
            "oc",
            "oc_post",
            "adapter_health",
            "OPENCODE",
            "OPENCODE_ENV_FILE",
            "UAT_SERVICE",
            "TASK_PROJECT_DIR",
            "TASK_AGENT",
        ):
            self.assertFalse(hasattr(bot, name), name)
        source = Path(bot.__file__).read_text(encoding="utf-8")
        for forbidden in (
            "OPENCODE_ENV_FILE",
            "adapter_health",
            "def oc(",
            "def oc_post(",
            "/global/health",
            "/provider",
            '"/agent"',
            '"/session"',
            "RUSTURISTO-C1",
            "telegram-staging",
        ):
            self.assertNotIn(forbidden, source, forbidden)

    def test_runtime_commands_use_adapter_runtime_endpoints(self):
        cases = [
            ("/health", {"/runtime-health", "/runtime-projects", "/runtime-sessions"}),
            ("/models", {"/runtime-models"}),
            ("/agents", {"/runtime-agents"}),
            ("/sessions", {"/runtime-sessions"}),
        ]
        for command, expected in cases:
            with self.subTest(command=command):
                self.sent.clear()
                self.adapter_calls.clear()
                bot.handle(self.message(command))
                called = {route for route, _ in self.adapter_calls}
                self.assertTrue(expected.issubset(called), called)
                self.assertTrue(self.sent)

    def test_adapter_request_signs_timestamp_nonce_body_with_hmac(self):
        with patch.object(
            bot, "request_json", return_value={"ok": True}
        ) as request_json:
            result = _REAL_ADAPTER_REQUEST("/runtime-health", {"probe": "yes"})
        self.assertEqual(result, {"ok": True})
        args, kwargs = request_json.call_args
        url, body = args
        headers = kwargs["headers"]
        self.assertEqual(url, bot.ADAPTER_URL + "/runtime-health")
        self.assertEqual(body, b'{"probe":"yes"}')
        timestamp = headers["X-Adapter-Timestamp"]
        nonce = headers["X-Adapter-Nonce"]
        signature = headers["X-Adapter-Signature"]
        self.assertTrue(timestamp.isdigit())
        self.assertRegex(nonce, r"^[A-Za-z0-9_-]{16,100}$")
        message = timestamp.encode() + b"." + nonce.encode() + b"." + body
        expected = hmac.new(
            bot.ADAPTER_SECRET.encode(), message, hashlib.sha256
        ).hexdigest()
        self.assertTrue(hmac.compare_digest(expected, signature))

        for bad_secret in ("", "short", "x" * 31):
            with self.subTest(secret=bad_secret):
                with patch.object(bot, "ADAPTER_SECRET", bad_secret), patch.object(
                    bot, "request_json"
                ) as blocked:
                    with self.assertRaises(RuntimeError):
                        _REAL_ADAPTER_REQUEST("/runtime-health", {})
                    blocked.assert_not_called()

    def test_build_task_service_creates_task_for_allowlisted_message(self):
        service = bot.build_task_service(self.message("/task inspect"))
        task_id = service.create_task(str(_PROJECT), "inspect repository")
        row = bot.TASK_STORE.get(task_id, 200)
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "QUEUED")
        self.assertEqual(row["user_id"], 100)
        self.assertEqual(row["project_dir"], str(_PROJECT))
        self.assertIsNone(row["session_id"])

    def test_build_task_service_denies_unauthorized_message(self):
        service = bot.build_task_service(self.message("inspect", user_id=999))
        with self.assertRaises(AuthorizationError):
            service.create_task(str(_PROJECT), "inspect repository")

    def test_task_command_queues_via_service_without_session_or_execution(self):
        bot.ACTIVE_PROJECTS[200] = "alpha"
        before = {row["task_id"] for row in bot.TASK_STORE.list_for_chat(200, 50)}
        created_calls = []
        real_factory = bot.build_task_service

        class SpyService:
            def __init__(self, inner):
                self.inner = inner

            def create_task(self, project_dir, prompt):
                created_calls.append((project_dir, prompt))
                return self.inner.create_task(project_dir, prompt)

            def list_tasks(self, *args, **kwargs):
                return self.inner.list_tasks(*args, **kwargs)

            def get_task(self, *args, **kwargs):
                return self.inner.get_task(*args, **kwargs)

        with patch.object(
            bot,
            "build_task_service",
            side_effect=lambda message: SpyService(real_factory(message)),
        ):
            bot.handle(self.message("/task inspect repository"))

        self.assertEqual(created_calls, [(str(_PROJECT), "inspect repository")])
        after = {row["task_id"] for row in bot.TASK_STORE.list_for_chat(200, 50)}
        new_ids = after - before
        self.assertEqual(len(new_ids), 1)
        row = bot.TASK_STORE.get(next(iter(new_ids)), 200)
        self.assertEqual(row["status"], "QUEUED")
        self.assertIsNone(row["session_id"])
        self.assertIsNone(row["response"])

        routes = [route for route, _ in self.adapter_calls]
        self.assertIn("/runtime-models", routes)
        self.assertNotIn("/sessions", routes)
        self.assertTrue(all(route.startswith("/runtime-") for route in routes), routes)
        combined = self.combined_sent()
        self.assertIn("QUEUED", combined)
        self.assertIn("не запускалось", combined)
        self.assertIn("не настроен", combined)

    def test_task_without_selected_project_creates_no_task(self):
        bot.ACTIVE_PROJECTS.pop(200, None)
        before = {row["task_id"] for row in bot.TASK_STORE.list_for_chat(200, 50)}
        bot.handle(self.message("/task inspect repository"))
        after = {row["task_id"] for row in bot.TASK_STORE.list_for_chat(200, 50)}
        self.assertEqual(before, after)
        self.assertNotIn("/sessions", [route for route, _ in self.adapter_calls])
        self.assertNotIn("/runtime-models", [route for route, _ in self.adapter_calls])
        self.assertIn("/project", self.combined_sent())

    def test_task_reports_route_preview_unavailable_when_runtime_models_fail(self):
        bot.ACTIVE_PROJECTS[200] = "alpha"
        before = {row["task_id"] for row in bot.TASK_STORE.list_for_chat(200, 50)}

        def failing_adapter(route, payload=None):
            self.adapter_calls.append((route, payload))
            if route == "/runtime-models":
                raise RuntimeError("runtime unavailable")
            raise AssertionError(f"unexpected adapter route: {route}")

        with patch.object(bot, "adapter_request", side_effect=failing_adapter):
            bot.handle(self.message("/task inspect repository"))

        after = {row["task_id"] for row in bot.TASK_STORE.list_for_chat(200, 50)}
        new_ids = after - before
        self.assertEqual(len(new_ids), 1)
        row = bot.TASK_STORE.get(next(iter(new_ids)), 200)
        self.assertEqual(row["status"], "QUEUED")
        combined = self.combined_sent()
        self.assertIn("недоступен", combined)
        self.assertIn("QUEUED", combined)

    def test_projects_listing_and_project_selection(self):
        bot.handle(self.message("/projects"))
        listing = self.combined_sent()
        self.assertIn("alpha", listing)
        self.assertIn("ALPHA", listing)
        self.assertIn("beta", listing)
        self.assertNotIn(str(_PROJECT), listing)

        self.sent.clear()
        bot.handle(self.message("/project alpha"))
        self.assertEqual(bot.ACTIVE_PROJECTS.get(200), "alpha")
        self.assertIn("alpha", self.combined_sent())

        self.sent.clear()
        bot.handle(self.message("/project missing"))
        self.assertEqual(bot.ACTIVE_PROJECTS.get(200), "alpha")
        self.assertIn("не найден", self.combined_sent())

        self.sent.clear()
        bot.handle(self.message("/project beta"))
        self.assertEqual(bot.ACTIVE_PROJECTS.get(200), "alpha")
        self.assertIn("не найден", self.combined_sent())

    def test_project_without_selection_shows_no_default(self):
        bot.ACTIVE_PROJECTS.pop(200, None)
        bot.handle(self.message("/project"))
        self.assertIn("/project", self.combined_sent())
        self.assertNotIn("alpha", bot.ACTIVE_PROJECTS.values())

    def test_new_session_uses_selected_project_not_hardcoded(self):
        bot.ACTIVE_PROJECTS[200] = "alpha"
        bot.handle(self.message("/new_session demo"))
        session_calls = [
            payload for route, payload in self.adapter_calls if route == "/sessions"
        ]
        self.assertEqual(session_calls, [{"project": "alpha", "label": "demo"}])
        combined = self.combined_sent()
        self.assertIn("alpha", combined)
        self.assertNotIn("RUSTURISTO-C1", combined)

    def test_new_session_requires_selected_project(self):
        bot.ACTIVE_PROJECTS.pop(200, None)
        bot.handle(self.message("/new_session demo"))
        self.assertNotIn("/sessions", [route for route, _ in self.adapter_calls])
        self.assertIn("/project", self.combined_sent())

    def test_tasks_and_task_result_use_authenticated_service_reads(self):
        calls = []
        real_factory = bot.build_task_service

        class SpyService:
            def __init__(self, inner):
                self.inner = inner

            def list_tasks(self, chat_id, limit=10):
                calls.append(("list_tasks", chat_id, limit))
                return [{
                    "task_id": "uat-test",
                    "status": "QUEUED",
                    "created_at": "2026-12-17T00:00:00+00:00",
                }]

            def get_task(self, task_id, chat_id):
                calls.append(("get_task", task_id, chat_id))
                return {
                    "task_id": task_id,
                    "status": "QUEUED",
                    "response": None,
                    "error": None,
                }

            def create_task(self, *args, **kwargs):
                raise AssertionError("unexpected create_task")

        with patch.object(
            bot,
            "build_task_service",
            side_effect=lambda message: SpyService(real_factory(message)),
        ):
            bot.handle(self.message("/tasks"))
            bot.handle(self.message("/task_result uat-test"))

        self.assertIn(("list_tasks", 200, 10), calls)
        self.assertIn(("get_task", "uat-test", 200), calls)
        combined = self.combined_sent()
        self.assertIn("uat-test", combined)
        self.assertIn("QUEUED", combined)

    def test_panel_screens_use_adapter_runtime_endpoints(self):
        cases = [
            ("st", {"/runtime-health", "/runtime-sessions"}),
            ("tm", {"/runtime-agents", "/runtime-models"}),
            ("ss", {"/runtime-sessions"}),
            ("ds", {"/runtime-agents"}),
            ("rp", {"/runtime-sessions"}),
            ("qa", {"/runtime-agents", "/runtime-sessions"}),
        ]
        for screen, expected in cases:
            with self.subTest(screen=screen):
                self.adapter_calls.clear()
                title, _ = bot._panel_render(screen, 100, 200)
                routes = {route for route, _ in self.adapter_calls}
                self.assertTrue(expected.issubset(routes), routes)
                self.assertNotIn("Не удалось загрузить данные", title)

    def test_unauthorized_message_is_ignored(self):
        bot.handle(self.message("/projects", user_id=999))
        bot.handle(self.message("/task inspect", chat_type="group"))
        self.assertEqual(self.sent, [])
        self.assertEqual(bot.ACTIVE_PROJECTS, {})


if __name__ == "__main__":
    unittest.main()
