"""Budget ledger tests: deterministic, local SQLite only; no paid inference."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.server import _apply_budget_headers
from model_hub.budget import (
    BudgetError, BudgetExceeded, TaskBudgetLedger, estimate_request_cost,
)


class BudgetEstimateTests(unittest.TestCase):
    def test_estimate_is_bounded_by_utf8_input_and_output_limit(self):
        payload = {"messages": [{"role": "user", "content": "Привет мир"}], "max_tokens": 100}
        amount, input_tokens, output_tokens = estimate_request_cost(
            payload, input_price_rub_per_million=6, output_price_rub_per_million=31
        )
        self.assertGreaterEqual(input_tokens, len("Привет мир".encode("utf-8")))
        self.assertEqual(output_tokens, 100)
        self.assertGreater(amount, 0)

    def test_tool_schemas_are_included_in_input_reservation(self):
        base = {"messages": [{"role": "user", "content": "run a tool"}], "max_tokens": 100}
        with_tools = {
            **base,
            "tools": [{"type": "function", "function": {
                "name": "large_tool",
                "description": "x" * 5000,
                "parameters": {"type": "object", "properties": {"value": {"type": "string"}}},
            }}],
        }
        base_cost, base_tokens, _ = estimate_request_cost(
            base, input_price_rub_per_million=100, output_price_rub_per_million=100
        )
        tool_cost, tool_tokens, _ = estimate_request_cost(
            with_tools, input_price_rub_per_million=100, output_price_rub_per_million=100
        )
        self.assertGreater(tool_tokens, base_tokens)
        self.assertGreater(tool_cost, base_cost)

    def test_unknown_or_unbounded_request_is_rejected(self):
        with self.assertRaises(BudgetError):
            estimate_request_cost({"messages": []}, input_price_rub_per_million=None,
                                  output_price_rub_per_million=1)
        with self.assertRaises(BudgetError):
            estimate_request_cost({"messages": []}, input_price_rub_per_million=1,
                                  output_price_rub_per_million=1)
        with self.assertRaises(BudgetError):
            estimate_request_cost({"messages": [], "max_tokens": 0},
                                  input_price_rub_per_million=1,
                                  output_price_rub_per_million=1)


class BudgetHeaderTests(unittest.TestCase):
    def test_opencode_headers_become_task_metadata(self):
        class Headers(dict):
            def get(self, key, default=None):
                return super().get(key.casefold(), default)
        payload = {"model": "beget/test", "metadata": {"source": "opencode"}}
        headers = Headers({
            "x-uat-task-id": "ses_123",
            "x-uat-request-id": "req_123",
            "x-uat-budget-rub": "90",
        })
        _apply_budget_headers(payload, headers)
        self.assertEqual(payload["metadata"]["task_id"], "ses_123")
        self.assertEqual(payload["metadata"]["request_id"], "req_123")
        self.assertEqual(payload["metadata"]["budget_rub"], 90)
        self.assertEqual(payload["metadata"]["source"], "opencode")

    def test_invalid_budget_header_is_ignored(self):
        class Headers(dict):
            def get(self, key, default=None):
                return super().get(key.casefold(), default)
        payload = {"model": "beget/test"}
        _apply_budget_headers(payload, Headers({"x-uat-budget-rub": "500"}))
        self.assertNotIn("metadata", payload)


class TaskBudgetLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = TaskBudgetLedger(Path(self.temp.name) / "budget.sqlite3", now=lambda: 1000.0)

    def tearDown(self):
        self.temp.cleanup()

    def test_reserve_settle_and_remaining_balance(self):
        self.ledger.reserve("task-1", 30, "req-1", 10)
        snap = self.ledger.snapshot("task-1")
        self.assertEqual(snap.reserved_rub, 10)
        self.assertEqual(snap.remaining_rub, 20)
        settled = self.ledger.settle("req-1", 7.5)
        self.assertEqual(settled.spent_rub, 7.5)
        self.assertEqual(settled.reserved_rub, 0)
        self.assertEqual(settled.remaining_rub, 22.5)

    def test_prevents_reservation_over_budget(self):
        self.ledger.reserve("task-2", 30, "req-1", 20)
        with self.assertRaises(BudgetExceeded):
            self.ledger.reserve("task-2", 30, "req-2", 10.01)

    def test_overrun_is_recorded_and_locks_task(self):
        self.ledger.reserve("task-3", 30, "req-1", 10)
        snap = self.ledger.settle("req-1", 31)
        self.assertTrue(snap.exhausted)
        with self.assertRaises(BudgetExceeded):
            self.ledger.reserve("task-3", 30, "req-2", 0.01)

    def test_duplicate_request_id_cannot_be_replayed(self):
        self.ledger.reserve("task-replay", 30, "same-request", 1)
        with self.assertRaises(BudgetError):
            self.ledger.reserve("task-replay", 30, "same-request", 1)

    def test_limit_cannot_change_mid_task(self):
        self.ledger.reserve("task-4", 60, "req-1", 1)
        with self.assertRaises(BudgetError):
            self.ledger.reserve("task-4", 90, "req-2", 1)

    def test_released_reservation_returns_capacity(self):
        self.ledger.reserve("task-5", 30, "req-1", 25)
        snap = self.ledger.release("req-1")
        self.assertEqual(snap.reserved_rub, 0)
        self.assertEqual(snap.remaining_rub, 30)

    def test_ledger_survives_reopen(self):
        path = Path(self.temp.name) / "persist.sqlite3"
        first = TaskBudgetLedger(path, now=lambda: 1000.0)
        first.reserve("task-6", 120, "req-1", 25)
        second = TaskBudgetLedger(path, now=lambda: 1001.0)
        self.assertEqual(second.snapshot("task-6").reserved_rub, 25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
