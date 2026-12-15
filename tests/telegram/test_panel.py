from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "telegram-bot"))
os.environ.setdefault("ALLOWED_USER_IDS", "123")
os.environ.setdefault("ALLOWED_CHAT_IDS", "456")
# Keep tests isolated from host-specific secret files, including on root-run CI.
os.environ["RUSTURISTO_TELEGRAM_ENV"] = "/tmp/uat-test-telegram.env"
os.environ["OPENCODE_ENV_FILE"] = "/tmp/uat-test-opencode.env"
os.environ["ADAPTER_ENV_FILE"] = "/tmp/uat-test-adapter.env"

import bot


class TelegramPanelTests(unittest.TestCase):
    def setUp(self):
        bot.PANEL_TOKENS.clear()
        bot.PANEL_STACKS.clear()
        bot.PANEL_INPUT.clear()
        bot.PANEL_DRAFTS.clear()
        bot.PANEL_RATE.clear()

    def actions_for(self, keyboard):
        actions = {}
        for row in keyboard:
            for button in row:
                token = button["callback_data"].removeprefix("uat:")
                actions[button["text"]] = bot.PANEL_TOKENS[token]["action"]
        return actions

    def test_home_menu_has_six_expected_sections(self):
        title, keyboard = bot._panel_render("mn", 123, 456)
        self.assertIn("UNIVERSAL-AI-TEAM", title)
        actions = self.actions_for(keyboard)
        self.assertEqual(
            set(actions),
            {
                "📁 Проекты",
                "🤖 Агенты",
                "🧠 Модели",
                "📋 Задачи",
                "📊 Отчёты и QA",
                "⚙️ Состояние системы",
                "🔄 Обновить",
            },
        )
        self.assertEqual(actions["📁 Проекты"], "open:pr")
        self.assertEqual(actions["📋 Задачи"], "open:nw")

    def test_project_screen_is_explicitly_informational(self):
        title, keyboard = bot._panel_render("pr", 123, 456)
        self.assertIn("переключение рабочего контекста ещё не подключено", title)
        actions = self.actions_for(keyboard)
        self.assertEqual(actions["RUSTURISTO · read-only"], "project:rusturisto")
        self.assertEqual(actions["BONUSFERA · read-only"], "project:bonusfera")

    def test_project_detail_does_not_claim_execution(self):
        for screen, project in (
            ("pj_rusturisto", "RUSTURISTO"),
            ("pj_bonusfera", "BONUSFERA"),
        ):
            title, _ = bot._panel_render(screen, 123, 456)
            self.assertIn(project, title)
            self.assertIn("registered_unverified", title)
            self.assertIn("Исполнение задач: отключено", title)
            self.assertIn("не переключает OpenCode", title)

    def test_start_and_panel_both_open_main_menu(self):
        message = {
            "from": {"id": 123},
            "chat": {"id": 456, "type": "private"},
            "text": "/start",
        }
        with patch.object(bot, "is_authorized", return_value=True), \
             patch.object(bot, "_panel_send") as panel_send, \
             patch.object(bot, "send") as send:
            bot.handle(message)
            message["text"] = "/panel"
            bot.handle(message)

        self.assertEqual(panel_send.call_count, 2)
        self.assertEqual(panel_send.call_args_list[0].args, (456, 123, "mn"))
        self.assertEqual(panel_send.call_args_list[1].args, (456, 123, "mn"))
        send.assert_not_called()
        self.assertEqual(bot.PANEL_STACKS[456], ["mn"])

    def test_agents_and_models_are_separate_read_only_screens(self):
        with patch.object(bot, "oc", side_effect=[
            [{"name": "lead", "mode": "primary", "description": "Coordinator"}],
            {"all": [{"id": "beget", "name": "Beget", "models": {
                "gpt-6.2-sol": {"status": "active"}
            }}]},
        ]):
            agents, _ = bot._panel_render("ag", 123, 456)
            models, _ = bot._panel_render("md", 123, 456)
        self.assertIn("Агенты OpenCode", agents)
        self.assertIn("lead", agents)
        self.assertIn("Модели OpenCode", models)
        self.assertIn("gpt-6.2-sol", models)


if __name__ == "__main__":
    unittest.main()
