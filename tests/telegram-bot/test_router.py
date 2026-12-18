import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TELEGRAM_BOT = ROOT / "integrations" / "telegram-bot"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TELEGRAM_BOT) not in sys.path:
    sys.path.insert(0, str(TELEGRAM_BOT))

from router import active_model_ids, build_route, classify_level, format_route, load_policy


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.policy = load_policy()

    def providers(self, models):
        grouped = {}
        for item in models:
            provider, model = item.split("/", 1)
            grouped.setdefault(provider, {})[model] = {"status": "active"}
        return {"all": [{"id": provider, "models": values} for provider, values in grouped.items()]}

    def test_active_model_ids_only_include_active_models(self):
        data = {"all": [{"id": "opencode", "models": {
            "deepseek-v4.1-flash-free": {"status": "active"},
            "old-model": {"status": "disabled"},
        }}]}
        self.assertEqual(active_model_ids(data), {"opencode/deepseek-v4.1-flash-free"})

    def test_production_signal_forces_critical(self):
        level, _ = classify_level("Небольшая правка production сервера", self.policy)
        self.assertEqual(level, 6)

    def test_integration_routes_to_advanced_team(self):
        route = build_route(
            "Сделать интеграцию Telegram API и добавить тесты",
            self.providers(["opencode/deepseek-v4.1-flash-free",
                            "opencode/nemotron-3.5-lightning-free"]),
            self.policy,
        )
        self.assertEqual(route["level"], 3)
        self.assertIn("architect", [item["role"] for item in route["roles"]])
        self.assertEqual(route["execution_mode"], "PLAN_ONLY")

    def test_paid_models_are_not_selected_when_disabled(self):
        route = build_route("Спроектировать архитектуру", self.providers([
            "beget/claude-opus-5.5", "opencode/deepseek-v4.1-flash-free"
        ]), self.policy)
        self.assertTrue(all(
            not (item["selected_model"] or "").startswith("beget/")
            for item in route["roles"]
        ))

    def test_no_active_candidates_is_hold_not_guessed(self):
        route = build_route("Сделай простую задачу", self.providers([]), self.policy)
        self.assertEqual(route["status"], "HOLD_NO_ACTIVE_MODELS")
        self.assertTrue(all(item["selected_model"] is None for item in route["roles"]))
        self.assertIn("HOLD", format_route(route))

    def test_user_can_raise_level_but_not_lower_risk_level(self):
        route = build_route("Ответь коротко", self.providers([]), self.policy, requested_level=4)
        self.assertEqual(route["level"], 4)
        route = build_route("Измени production конфигурацию", self.providers([]), self.policy, requested_level=2)
        self.assertEqual(route["level"], 6)


if __name__ == "__main__":
    unittest.main()
