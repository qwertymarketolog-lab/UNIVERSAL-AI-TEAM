"""Unit-тесты Telegram-интерфейса OpenCode Dispatcher (mock, stdlib)."""
import copy
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))
sys.path.insert(0, str(ROOT / "tests" / "opencode"))

import dispatcher
import telegram_interface
from mock_opencode import (
    MockOpenCodeServer,
    DEFAULT_AGENTS,
    DEFAULT_FREE_MODELS,
    provider_payload,
    agents_payload,
)


class FakeDispatcher:
    def __init__(self, plan):
        self._plan = plan
        self.dispatch_calls = []
        self._policy = None

    def plan(self, *args, **kwargs):
        return self._plan

    def dispatch_plan(self, plan, allowed_directories=None):
        self.dispatch_calls.append((plan, allowed_directories))
        return {"status": "COMPLETED", "task_id": plan.get("task_id")}


class TelegramInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project = base / "project"
        self.project.mkdir()
        self.server = MockOpenCodeServer()
        self.client = dispatcher.OpenCodeClient(
            self.server.base_url,
            username="test-user",
            password="test-pass",
            timeout=5.0,
        )
        self.real_dispatcher = dispatcher.OpenCodeDispatcher(
            self.client,
            poll_interval=0.001,
            task_timeout=2.0,
        )
        self.plan = dispatcher.build_plan(
            "TG1",
            "Ответь коротко",
            self.project,
            [self.project],
            provider_payload(DEFAULT_FREE_MODELS),
            agents_payload(DEFAULT_AGENTS),
            requested_level=1,
        )
        self.assertEqual(self.plan["status"], "READY")

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def test_preview_does_not_create_sessions_and_hides_token_in_text(self):
        bridge = telegram_interface.TelegramDispatchBridge(self.real_dispatcher)
        preview = bridge.preview(
            "TG1",
            "Ответь коротко",
            self.project,
            [self.project],
            requested_level=1,
            provider_data=provider_payload(DEFAULT_FREE_MODELS),
            agents_data=agents_payload(DEFAULT_AGENTS),
        )
        self.assertIs(preview["sessions_created"], False)
        self.assertEqual(preview["plan"]["status"], "READY")
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        self.assertEqual(self.server.message_posts(), [])

        text = preview["text"]
        self.assertIn("Предпросмотр", text)
        self.assertIn("READ_ONLY", text)
        self.assertIn("Подтверждение одноразовое", text)
        self.assertNotIn(preview["token"], text)
        self.assertNotIn("callback", text.casefold())

        callback = preview["callback_confirm"]
        self.assertTrue(
            callback.startswith(
                telegram_interface.CALLBACK_PREFIX
                + telegram_interface.ACTION_CONFIRM
                + ":"
            )
        )
        action, token = telegram_interface.parse_callback_data(callback)
        self.assertEqual(action, "confirm")
        self.assertEqual(token, preview["token"])
        cancel_action, cancel_token = telegram_interface.parse_callback_data(
            preview["callback_cancel"]
        )
        self.assertEqual(cancel_action, "cancel")
        self.assertEqual(cancel_token, preview["token"])

        preview2 = bridge.preview(
            "TG2",
            "Ответь коротко",
            self.project,
            [self.project],
            requested_level=1,
        )
        self.assertEqual(preview2["plan"]["status"], "READY")
        self.assertTrue(self.server.requests_of("GET", "/provider"))
        self.assertEqual(self.server.requests_of("POST", "/session"), [])

    def test_confirmation_is_required_bound_expiring_and_single_use(self):
        fake = FakeDispatcher(self.plan)
        now = [1000.0]
        gate = telegram_interface.ConfirmationGate(
            ttl_seconds=10.0,
            clock=lambda: now[0],
        )
        bridge = telegram_interface.TelegramDispatchBridge(fake, gate=gate)
        preview = bridge.preview_plan(self.plan)
        token = preview["token"]

        with self.assertRaises(telegram_interface.ConfirmationError):
            bridge.confirm_and_dispatch(
                "bad-token", self.plan, allowed_directories=[self.project]
            )
        self.assertEqual(fake.dispatch_calls, [])

        modified = dict(self.plan)
        modified["objective"] = "другая задача"
        with self.assertRaises(telegram_interface.ConfirmationError):
            bridge.confirm_and_dispatch(
                token, modified, allowed_directories=[self.project]
            )
        self.assertEqual(fake.dispatch_calls, [])

        now[0] = 1011.0
        with self.assertRaises(telegram_interface.ConfirmationError):
            bridge.confirm_and_dispatch(
                token, self.plan, allowed_directories=[self.project]
            )
        self.assertEqual(fake.dispatch_calls, [])

        preview2 = bridge.preview_plan(self.plan)
        token2 = preview2["token"]
        result = bridge.confirm_and_dispatch(
            token2, self.plan, allowed_directories=[self.project]
        )
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(len(fake.dispatch_calls), 1)
        self.assertEqual(fake.dispatch_calls[0][0], self.plan)
        self.assertEqual(fake.dispatch_calls[0][1], [self.project])

        with self.assertRaises(telegram_interface.ConfirmationError):
            bridge.confirm_and_dispatch(
                token2, self.plan, allowed_directories=[self.project]
            )
        self.assertEqual(len(fake.dispatch_calls), 1)

    def test_confirm_and_dispatch_runs_real_dispatcher_once(self):
        bridge = telegram_interface.TelegramDispatchBridge(self.real_dispatcher)
        preview = bridge.preview(
            "TG3",
            "Ответь коротко",
            self.project,
            [self.project],
            requested_level=1,
        )
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        result = bridge.confirm_and_dispatch(
            preview["token"],
            preview["plan"],
            allowed_directories=[self.project],
        )
        self.assertEqual(result["status"], "COMPLETED")
        created_after_first = len(self.server.created_sessions())
        self.assertGreaterEqual(created_after_first, 4)
        with self.assertRaises(telegram_interface.ConfirmationError):
            bridge.confirm_and_dispatch(
                preview["token"],
                preview["plan"],
                allowed_directories=[self.project],
            )
        self.assertEqual(
            len(self.server.created_sessions()), created_after_first
        )

    def test_formatters_russian_and_bounded(self):
        token_info = {
            "expires_at": 1000.0,
            "ttl_seconds": 300.0,
            "token": "SECRET_TOKEN_SHOULD_NOT_APPEAR",
        }
        text = telegram_interface.format_preview_ru(
            self.plan, token_info, max_chars=4000
        )
        self.assertNotIn("SECRET_TOKEN_SHOULD_NOT_APPEAR", text)
        self.assertIn("Предпросмотр", text)
        self.assertIn("READ_ONLY", text)
        self.assertIn("Подтверждение одноразовое", text)

        hold_plan = dict(self.plan)
        hold_plan["status"] = "HOLD"
        hold_plan["hold_reasons"] = ["нет бесплатной модели"]
        hold_text = telegram_interface.format_preview_ru(hold_plan, None)
        self.assertIn("Причины HOLD", hold_text)
        self.assertIn("нет бесплатной модели", hold_text)

        result = {
            "task_id": "TG4",
            "status": "BLOCKED",
            "level": 2,
            "level_name": "Standard",
            "parent_session_id": "ses_1",
            "sessions": [
                {
                    "role": "qa",
                    "label": "QA",
                    "model": "opencode/nemotron-3.5-lightning-free",
                    "session_id": "ses_2",
                    "status": "COMPLETED",
                    "truncated": True,
                }
            ],
            "skipped": ["designer"],
            "lead_final": "Итог Lead",
            "error": "Таймаут ожидания",
            "limitations": ["ограничение 1"],
        }
        rtext = telegram_interface.format_result_ru(result, max_chars=5000)
        self.assertIn("Результат", rtext)
        self.assertIn("BLOCKED", rtext)
        self.assertIn("QA", rtext)
        self.assertIn("ответ обрезан", rtext)
        self.assertIn("Таймаут ожидания", rtext)
        self.assertIn("Пропущенные роли: designer", rtext)
        self.assertIn("ограничение 1", rtext)
        self.assertLessEqual(
            len(telegram_interface.format_result_ru(result, max_chars=80)),
            80,
        )

    def test_callback_parsing_and_validation(self):
        self.assertEqual(
            telegram_interface.parse_callback_data("uatdisp:confirm:abc"),
            ("confirm", "abc"),
        )
        self.assertEqual(
            telegram_interface.parse_callback_data("uatdisp:cancel:abc"),
            ("cancel", "abc"),
        )
        self.assertEqual(
            telegram_interface.parse_callback_data("uatdisp:confirm"),
            (None, None),
        )
        self.assertEqual(
            telegram_interface.parse_callback_data("uatdisp:other:abc"),
            (None, None),
        )
        self.assertEqual(
            telegram_interface.parse_callback_data(None), (None, None)
        )
        self.assertEqual(
            telegram_interface.parse_callback_data("prefix"), (None, None)
        )
        with self.assertRaises(telegram_interface.TelegramInterfaceError):
            telegram_interface.ConfirmationGate(ttl_seconds=0)
        with self.assertRaises(telegram_interface.TelegramInterfaceError):
            telegram_interface.ConfirmationGate(ttl_seconds=True)
        with self.assertRaises(telegram_interface.TelegramInterfaceError):
            telegram_interface.canonical_plan_hash(["not", "dict"])
        with self.assertRaises(telegram_interface.TelegramInterfaceError):
            telegram_interface.format_preview_ru("not dict")

    def test_confirm_requires_allowed_directories_and_does_not_consume_token(
        self,
    ):
        fake = FakeDispatcher(self.plan)
        gate = telegram_interface.ConfirmationGate(ttl_seconds=60.0)
        bridge = telegram_interface.TelegramDispatchBridge(fake, gate=gate)
        p_missing = bridge.preview_plan(self.plan)
        with self.assertRaises(telegram_interface.TelegramInterfaceError):
            bridge.confirm_and_dispatch(p_missing["token"], self.plan)
        self.assertEqual(fake.dispatch_calls, [])
        res = bridge.confirm_and_dispatch(
            p_missing["token"],
            self.plan,
            allowed_directories=[self.project],
        )
        self.assertEqual(res["status"], "COMPLETED")
        self.assertEqual(len(fake.dispatch_calls), 1)

    def test_cancel_invalidates_confirmation(self):
        fake = FakeDispatcher(self.plan)
        gate = telegram_interface.ConfirmationGate(ttl_seconds=60.0)
        bridge = telegram_interface.TelegramDispatchBridge(fake, gate=gate)
        p = bridge.preview_plan(self.plan)
        self.assertTrue(bridge.cancel(p["token"]))
        with self.assertRaises(telegram_interface.ConfirmationError):
            bridge.confirm_and_dispatch(
                p["token"], self.plan, allowed_directories=[self.project]
            )
        self.assertEqual(fake.dispatch_calls, [])
        self.assertFalse(bridge.cancel(p["token"]))
        self.assertFalse(bridge.cancel(""))
        self.assertFalse(bridge.cancel("unknown"))

    def test_preview_plan_rejects_paid_or_non_guaranteed_free_models(self):
        bridge = telegram_interface.TelegramDispatchBridge(
            FakeDispatcher(self.plan)
        )
        forged = copy.deepcopy(self.plan)
        ready = next(
            role for role in forged["roles"] if role["status"] == "READY"
        )
        ready["model"] = "beget/claude-opus-5.5"
        ready["provider_id"] = "beget"
        ready["model_id"] = "claude-opus-5.5"
        with self.assertRaises(dispatcher.ConfigurationError):
            bridge.preview_plan(forged)

        forged2 = copy.deepcopy(self.plan)
        ready2 = next(
            role for role in forged2["roles"] if role["status"] == "READY"
        )
        ready2["model"] = "opencode/big-pickle"
        ready2["provider_id"] = "opencode"
        ready2["model_id"] = "big-pickle"
        with self.assertRaises(dispatcher.ConfigurationError):
            bridge.preview_plan(forged2)

    def test_dispatcher_module_identity_and_formatter_robustness(self):
        self.assertIs(telegram_interface._load_dispatcher(), dispatcher)
        text = telegram_interface.format_preview_ru(
            self.plan,
            {"expires_at": "bad", "ttl_seconds": "bad"},
            max_chars=4000,
        )
        self.assertIn("Предпросмотр", text)


if __name__ == "__main__":
    unittest.main()
