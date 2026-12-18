"""Integration tests: AnyModel admission inside OpenCode Dispatcher (mock)."""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))
sys.path.insert(0, str(ROOT / "tests" / "opencode"))

import dispatcher
import provider_policy as pp
from mock_opencode import (
    MockOpenCodeServer,
    DEFAULT_AGENTS,
    DEFAULT_FREE_MODELS,
    provider_payload,
    agents_payload,
)

FIXED_NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
FRESH_AT = "2026-12-17T11:55:00Z"
ENDPOINT = "https://anymodel.org/v1"
LIGHTNING = "anymodel/am/nemotron-3.5-lightning-30b-a3b"
ULTRA = "anymodel/am/nemotron-3-ultra-550b-a55b"
LAGUNA = "anymodel/am/laguna-xs-2.1"
ANYMODEL_MODELS = (LIGHTNING, ULTRA, LAGUNA)


def entry(model_id, *, active=True, unit="per_1m_tokens", inp=0, out=0):
    return {
        "id": model_id,
        "active": active,
        "billing_unit": unit,
        "input_coefficient": inp,
        "output_coefficient": out,
    }


def make_catalog(models=None, *, fetched_at=FRESH_AT, endpoint=ENDPOINT):
    if models is None:
        models = [
            entry("am/nemotron-3.5-lightning-30b-a3b"),
            entry("am/nemotron-3-ultra-550b-a55b"),
            entry("am/laguna-xs-2.1"),
        ]
    return {
        "source_endpoint": endpoint,
        "fetched_at": fetched_at,
        "models": models,
    }


def all_active_payload(any_model_models=ANYMODEL_MODELS, extra=None):
    mapping = {name: "active" for name in DEFAULT_FREE_MODELS}
    for name in any_model_models:
        mapping[name] = "active"
    if extra:
        mapping.update(extra)
    return provider_payload(mapping)


class AnyModelDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project = base / "project"
        self.project.mkdir()
        self.server = MockOpenCodeServer()
        self.server.providers_data = all_active_payload()
        self.client = dispatcher.OpenCodeClient(
            base_url=self.server.base_url,
            username="test-user",
            password="test-pass",
            timeout=5.0,
        )
        self.catalog_holder = {"raw": make_catalog()}

        def catalog_provider():
            value = self.catalog_holder["raw"]
            if isinstance(value, BaseException):
                raise value
            return value

        self.catalog_provider = catalog_provider
        self.dispatcher = self.make_dispatcher()

    def make_dispatcher(self, **kwargs):
        opts = {
            "poll_interval": 0.001,
            "task_timeout": 2.0,
            "anymodel_catalog_provider": self.catalog_provider,
            "now": lambda: FIXED_NOW,
        }
        opts.update(kwargs)
        return dispatcher.OpenCodeDispatcher(self.client, **opts)

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def test_anymodel_active_verified_zero_price_routed_and_sent(self):
        plan = self.dispatcher.plan(
            "AM1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        by_role = {item["role"]: item for item in plan["roles"]}
        self.assertEqual(by_role["qa"]["model"], LIGHTNING)
        self.assertEqual(by_role["qa"]["provider_id"], "anymodel")
        self.assertEqual(by_role["qa"]["model_id"], "am/nemotron-3.5-lightning-30b-a3b")
        self.assertEqual(by_role["qa"]["pricing_status"], "verified_zero_price")
        # Lead / Coder / Auditor remain on the existing OpenCode free models.
        for role in ("lead", "coder", "auditor"):
            self.assertTrue(by_role[role]["model"].startswith("opencode/"))

        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        posts = self.server.message_posts()
        qa_posts = [p for p in posts if p["body"]["agent"] == "qa"]
        self.assertEqual(len(qa_posts), 1)
        model = qa_posts[0]["body"]["model"]
        self.assertEqual(model["providerID"], "anymodel")
        self.assertEqual(model["modelID"], "am/nemotron-3.5-lightning-30b-a3b")
        for post in posts:
            if post["body"]["agent"] != "qa":
                self.assertEqual(post["body"]["model"]["providerID"], "opencode")
                self.assertTrue(post["body"]["model"]["modelID"].endswith("-free"))

    def test_inactive_catalog_entry_falls_back_to_opencode(self):
        self.catalog_holder["raw"] = make_catalog([
            entry("am/nemotron-3.5-lightning-30b-a3b", active=False),
            entry("am/nemotron-3-ultra-550b-a55b"),
            entry("am/laguna-xs-2.1"),
        ])
        plan = self.dispatcher.plan(
            "AM2", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["model"], "opencode/nemotron-3.5-lightning-free")
        self.assertEqual(qa["provider_id"], "opencode")

    def test_unknown_model_falls_back_to_opencode(self):
        self.catalog_holder["raw"] = make_catalog([
            entry("am/nemotron-3.5-lightning-30b-a3b"),
            entry("am/laguna-xs-2.1"),
        ])
        plan = self.dispatcher.plan(
            "AM3", "Сделать интеграцию API", self.project, [self.project],
            requested_level=3,
        )
        architect = next(
            item for item in plan["roles"] if item["role"] == "architect"
        )
        self.assertNotEqual(architect["model"], ULTRA)
        self.assertEqual(architect["model"], "opencode/deepseek-v4.1-flash-free")

    def test_unknown_price_and_nonzero_price_denied(self):
        missing = make_catalog([
            {
                "id": "am/nemotron-3.5-lightning-30b-a3b",
                "active": True,
                "billing_unit": "per_1m_tokens",
            }
        ])
        self.catalog_holder["raw"] = missing
        plan = self.dispatcher.plan(
            "AM4", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["provider_id"], "opencode")

        self.catalog_holder["raw"] = make_catalog([
            entry("am/nemotron-3.5-lightning-30b-a3b", inp=0.1, out=0)
        ])
        plan2 = self.dispatcher.plan(
            "AM5", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa2 = next(item for item in plan2["roles"] if item["role"] == "qa")
        self.assertEqual(qa2["provider_id"], "opencode")

        self.catalog_holder["raw"] = make_catalog([
            entry("am/nemotron-3.5-lightning-30b-a3b", inp=0, out=0.1)
        ])
        plan3 = self.dispatcher.plan(
            "AM6", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa3 = next(item for item in plan3["roles"] if item["role"] == "qa")
        self.assertEqual(qa3["provider_id"], "opencode")

    def test_untrusted_or_stale_catalog_denied(self):
        self.catalog_holder["raw"] = make_catalog(endpoint="https://evil.example/v1")
        plan = self.dispatcher.plan(
            "AM7", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["provider_id"], "opencode")

        self.catalog_holder["raw"] = make_catalog(fetched_at="2026-12-17T00:00:00Z")
        plan2 = self.dispatcher.plan(
            "AM8", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa2 = next(item for item in plan2["roles"] if item["role"] == "qa")
        self.assertEqual(qa2["provider_id"], "opencode")

    def test_malformed_catalog_denied(self):
        for bad in (
            "not-a-dict",
            {"source_endpoint": ENDPOINT, "fetched_at": FRESH_AT, "models": "bad"},
            {"source_endpoint": ENDPOINT, "fetched_at": FRESH_AT, "models": []},
        ):
            with self.subTest(bad=bad):
                self.catalog_holder["raw"] = bad
                plan = self.dispatcher.plan(
                    "AM9", "Ответь коротко", self.project, [self.project],
                    requested_level=1,
                )
                qa = next(item for item in plan["roles"] if item["role"] == "qa")
                self.assertEqual(qa["provider_id"], "opencode")

    def test_api_unavailable_denies_anymodel_but_opencode_still_works(self):
        self.catalog_holder["raw"] = RuntimeError("anymodel api down")
        plan = self.dispatcher.plan(
            "AM10", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        for item in plan["roles"]:
            self.assertEqual(item["provider_id"], "opencode")
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        for post in self.server.message_posts():
            self.assertEqual(post["body"]["model"]["providerID"], "opencode")

    def test_missing_api_key_denies_anymodel(self):
        def provider():
            return pp.AnyModelCatalogClient(env={}).fetch_raw()

        disp = self.make_dispatcher(anymodel_catalog_provider=provider)
        plan = disp.plan(
            "AM11", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["provider_id"], "opencode")

    def test_invocation_time_stale_catalog_blocks_send(self):
        plan = self.dispatcher.plan(
            "AM12", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["model"], LIGHTNING)

        switched = {"done": False}

        def hook(query, body):
            if not switched["done"] and isinstance(body, dict) and body.get("title", "").endswith("qa"):
                switched["done"] = True
                self.catalog_holder["raw"] = make_catalog(
                    fetched_at="2026-12-17T00:00:00Z"
                )
            return None

        self.server.on_create_session = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(switched["done"])
        qa_posts = [
            post for post in self.server.message_posts()
            if post["body"]["agent"] == "qa"
        ]
        self.assertEqual(qa_posts, [])
        self.assertIn("catalog_stale", str(result.get("error", "")))

    def test_invocation_time_nonzero_price_blocks_send(self):
        plan = self.dispatcher.plan(
            "AM13", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        switched = {"done": False}

        def hook(query, body):
            if not switched["done"] and isinstance(body, dict) and body.get("title", "").endswith("qa"):
                switched["done"] = True
                self.catalog_holder["raw"] = make_catalog([
                    entry("am/nemotron-3.5-lightning-30b-a3b", inp=1, out=1)
                ])
            return None

        self.server.on_create_session = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        qa_posts = [
            post for post in self.server.message_posts()
            if post["body"]["agent"] == "qa"
        ]
        self.assertEqual(qa_posts, [])
        self.assertIn("price_nonzero", str(result.get("error", "")))

    def test_invocation_time_runtime_unavailable_blocks_send(self):
        plan = self.dispatcher.plan(
            "AM14", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.server.providers_data = provider_payload(
            {name: "active" for name in DEFAULT_FREE_MODELS}
        )
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        qa_posts = [
            post for post in self.server.message_posts()
            if post["body"]["agent"] == "qa"
        ]
        self.assertEqual(qa_posts, [])
        self.assertIn("runtime", str(result.get("error", "")).casefold())

    def test_paid_models_never_selected_or_sent(self):
        self.server.providers_data = all_active_payload(
            extra={"beget/claude-opus-5.5": "active"}
        )
        self.catalog_holder["raw"] = make_catalog([
            entry("am/nemotron-3.5-lightning-30b-a3b", inp=1, out=0)
        ])
        plan = self.dispatcher.plan(
            "AM15", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        for item in plan["roles"]:
            if item["status"] == "READY":
                self.assertTrue(item["model"].startswith("opencode/"))
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        raw = json.dumps(
            [post["body"] for post in self.server.message_posts()],
            ensure_ascii=False,
        )
        self.assertNotIn("beget", raw)

    def test_opencode_free_routing_regression(self):
        self.server.providers_data = provider_payload(
            {name: "active" for name in DEFAULT_FREE_MODELS}
        )
        disp = dispatcher.OpenCodeDispatcher(
            self.client,
            poll_interval=0.001,
            task_timeout=2.0,
            now=lambda: FIXED_NOW,
        )
        plan = disp.plan(
            "REG1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        for item in plan["roles"]:
            self.assertEqual(item["provider_id"], "opencode")
            self.assertTrue(item["model"].endswith("-free") or "/" in item["model"])
        result = disp.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        for post in self.server.message_posts():
            self.assertEqual(post["body"]["model"]["providerID"], "opencode")
            self.assertTrue(post["body"]["model"]["modelID"].endswith("-free"))

    def test_independent_auditor_uses_distinct_opencode_model(self):
        plan = self.dispatcher.plan(
            "IND1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        by_role = {item["role"]: item for item in plan["roles"]}
        self.assertEqual(by_role["qa"]["model"], LIGHTNING)
        self.assertTrue(by_role["auditor"]["model"].startswith("opencode/"))
        self.assertNotEqual(by_role["auditor"]["model"], by_role["qa"]["model"])
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        sessions = {item["role"]: item for item in result["sessions"]}
        self.assertEqual(sessions["qa"]["actual_model"], LIGHTNING)
        self.assertNotEqual(
            sessions["auditor"]["actual_model"],
            sessions["qa"]["actual_model"],
        )
        self.assertTrue(sessions["auditor"]["actual_model"].startswith("opencode/"))

    def test_same_role_fallback_on_429(self):
        plan = self.dispatcher.plan(
            "FB1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["model"], LIGHTNING)

        state = {"qa_posts": 0}

        def hook(server, sid, body):
            if body.get("agent") == "qa":
                state["qa_posts"] += 1
                if state["qa_posts"] == 1:
                    return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        qa_record = next(
            item for item in result["sessions"] if item["role"] == "qa"
        )
        self.assertEqual(qa_record["planned_model"], LIGHTNING)
        self.assertEqual(
            qa_record["actual_model"], "opencode/nemotron-3.5-lightning-free"
        )
        self.assertIn(
            qa_record["actual_model"],
            self.dispatcher._policy["role_candidates"]["qa"],
        )
        self.assertEqual(qa_record["attempts"], 2)
        history_models = [entry["model"] for entry in qa_record["attempt_history"]]
        self.assertEqual(
            history_models,
            [LIGHTNING, "opencode/nemotron-3.5-lightning-free"],
        )
        # No cross-role model (e.g. architect's model) used for qa.
        self.assertNotIn(ULTRA, history_models)
        self.assertNotIn("opencode/deepseek-v4.1-flash-free", history_models)

    def test_no_cross_role_fallback(self):
        policy = copy.deepcopy(self.dispatcher._policy)
        policy["role_candidates"]["qa"] = [LIGHTNING]
        disp = self.make_dispatcher(policy=policy)
        plan = disp.plan(
            "FB2", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        qa = next(item for item in plan["roles"] if item["role"] == "qa")
        self.assertEqual(qa["model"], LIGHTNING)

        def hook(server, sid, body):
            if body.get("agent") == "qa":
                return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = disp.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        execution = next(
            item for item in result["executions"] if item["role"] == "qa"
        )
        self.assertEqual(execution["attempts"], 1)
        self.assertEqual(
            [entry["model"] for entry in execution["attempt_history"]],
            [LIGHTNING],
        )
        qa_posts = [
            post for post in self.server.message_posts()
            if post["body"]["agent"] == "qa"
        ]
        self.assertEqual(len(qa_posts), 1)
        self.assertEqual(qa_posts[0]["body"]["model"]["providerID"], "anymodel")

    def test_model_diagnostics_is_secret_free(self):
        key = "sk-test-diagnostic-secret-value"
        previous = os.environ.get("ANYMODEL_API_KEY")
        os.environ["ANYMODEL_API_KEY"] = key
        try:
            diag = self.dispatcher.model_diagnostics()
            rendered = json.dumps(diag, ensure_ascii=False)
            self.assertNotIn(key, rendered)
            self.assertEqual(diag["catalog"]["status"], "ok")
            self.assertTrue(diag["catalog"]["fresh"])
            qa_entries = diag["roles"]["qa"]
            self.assertEqual(qa_entries[0]["model"], LIGHTNING)
            self.assertTrue(qa_entries[0]["admitted"])
            self.assertEqual(
                qa_entries[0]["reason"], "anymodel_verified_zero_price"
            )
            self.assertIs(
                diag["provider_policy"]["automatic_paid_fallback"], False
            )
        finally:
            if previous is None:
                os.environ.pop("ANYMODEL_API_KEY", None)
            else:
                os.environ["ANYMODEL_API_KEY"] = previous

    def test_unverified_inference_models_remain_denied(self):
        # Catalog claims zero price and runtime marks them active, but only
        # Lightning has confirmed inference in config.
        plan3 = self.dispatcher.plan(
            "AMU1", "Сделать интеграцию API", self.project, [self.project],
            requested_level=3,
        )
        architect = next(
            item for item in plan3["roles"] if item["role"] == "architect"
        )
        self.assertEqual(architect["model"], "opencode/deepseek-v4.1-flash-free")
        self.assertNotEqual(architect["model"], ULTRA)

        plan5 = self.dispatcher.plan(
            "AMU2", "Подготовь стратегическую дорожную карту",
            self.project, [self.project], requested_level=5,
        )
        analyst = next(
            item for item in plan5["roles"] if item["role"] == "analyst"
        )
        self.assertEqual(analyst["model"], "opencode/subq-savant-1.4-free")
        self.assertNotEqual(analyst["model"], LAGUNA)

    def test_role_candidates_include_required_anymodel_models(self):
        policy = self.dispatcher._policy
        self.assertIn(ULTRA, policy["role_candidates"]["architect"])
        self.assertIn(LIGHTNING, policy["role_candidates"]["qa"])
        self.assertIn(LAGUNA, policy["role_candidates"]["analyst"])
        for role in ("lead", "coder", "auditor"):
            self.assertTrue(
                policy["role_candidates"][role][0].startswith("opencode/")
            )
        self.assertIs(policy["paid_models_enabled"], False)
        self.assertIs(policy["automatic_paid_fallback"], False)
        anymodel_policy = policy["provider_policy"]["anymodel"]
        self.assertEqual(
            set(anymodel_policy["inference_verified_models"]),
            {"am/nemotron-3.5-lightning-30b-a3b"},
        )
        self.assertIs(anymodel_policy["automatic_router_forbidden"], True)
        self.assertIs(anymodel_policy["paid_fallback"], False)


if __name__ == "__main__":
    unittest.main()
