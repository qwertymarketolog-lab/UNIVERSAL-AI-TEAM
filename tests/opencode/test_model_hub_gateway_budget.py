"""Gateway budget enforcement tests with mocked upstreams only."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.budget import TaskBudgetLedger
from model_hub.catalog import AVAILABILITY_ACTIVE, VERIFICATION_VERIFIED, ModelCatalog, ModelEntry
from model_hub.gateway import BudgetDenied, GatewayError, OpenAICompatibleGateway
from model_hub.providers import ProviderAdapter, ProviderRegistry
from model_hub.router import HubRouter


class GatewayBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = TaskBudgetLedger(Path(self.temp.name) / "budget.sqlite3")
        self.catalog = ModelCatalog([
            ModelEntry(
                provider="beget", model_id="paid-test",
                input_price=100, output_price=100, currency="RUB",
                billing_unit="per_1m_tokens",
                availability=AVAILABILITY_ACTIVE,
                verification_status=VERIFICATION_VERIFIED,
                quota_status="AVAILABLE", source="test",
            )
        ])
        self.providers = ProviderRegistry()
        self.providers.register(ProviderAdapter(
            name="beget", base_url="https://api-llm.beget.com/v1",
            api_key_resolver=lambda: "test-key",
        ))

    def tearDown(self):
        self.temp.cleanup()

    def payload(self, *, limit=30, request_id="req-1", fallback="opencode/test-free"):
        return {
            "model": "beget/paid-test",
            "messages": [{"role": "user", "content": "test"}],
            "max_tokens": 64,
            "metadata": {
                "task_id": "task-1", "request_id": request_id,
                "budget_rub": limit, "free_fallback_model": fallback,
            },
        }

    def gateway(self, transport, fallback=None):
        return OpenAICompatibleGateway(
            self.catalog, self.providers, HubRouter(self.catalog),
            transport=transport, allow_paid_execution=True,
            budget_ledger=self.ledger, free_fallback=fallback,
            free_fallback_models=frozenset({"opencode/test-free"}),
        )

    def test_paid_call_reserves_and_settles_reported_usage(self):
        gateway = self.gateway(lambda *_: {
            "id": "upstream-1", "model": "paid-test",
            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
        })
        result = gateway.chat_completions(self.payload())
        self.assertIn("uat_budget", result)
        self.assertGreater(result["uat_budget"]["remaining_rub"], 0)
        self.assertGreater(result["uat_budget"]["spent_rub"], 0)

    def test_budget_exhaustion_uses_only_allowlisted_free_executor(self):
        called = []
        def fallback(payload, model_id):
            called.append(model_id)
            return {"choices": [{"message": {"content": "free"}}]}
        gateway = self.gateway(lambda *_: self.fail("paid transport must not run"), fallback)
        payload = self.payload()
        payload["max_tokens"] = 32768
        payload["messages"] = [{"role": "user", "content": "x" * 1000000}]
        payload["metadata"]["budget_rub"] = 30
        # The configured prices are low, so make this request's input very large
        # and verify the conservative preflight rejects before transport.
        result = gateway.chat_completions(payload)
        self.assertEqual(called, ["opencode/test-free"])
        self.assertEqual(result["uat_fallback"]["reason"], "task_budget_exhausted")

    def test_provider_quota_exhaustion_releases_reservation_and_uses_free(self):
        called = []
        def transport(*_):
            raise GatewayError("upstream paid quota exhausted", status_code=429,
                               code="upstream_quota_exhausted")
        def fallback(payload, model_id):
            called.append(model_id)
            return {"choices": [{"message": {"content": "free after quota"}}]}
        gateway = self.gateway(transport, fallback)
        result = gateway.chat_completions(self.payload())
        self.assertEqual(called, ["opencode/test-free"])
        self.assertEqual(result["uat_fallback"]["reason"], "upstream_quota_exhausted")
        snapshot = self.ledger.snapshot("task-1")
        self.assertEqual(snapshot.reserved_rub, 0)
        self.assertEqual(snapshot.spent_rub, 0)

    def test_budget_exhaustion_without_free_executor_fails_closed(self):
        gateway = self.gateway(lambda *_: self.fail("paid transport must not run"))
        payload = self.payload()
        payload["max_tokens"] = 32768
        payload["messages"] = [{"role": "user", "content": "x" * 1000000}]
        with self.assertRaises(BudgetDenied):
            gateway.chat_completions(payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
