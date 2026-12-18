"""AnyModel catalog sync + real OpenCodeDispatcher integration tests.

Trace 3 (AnyModel catalog sync) uses mock catalog data — never invents
endpoints or performs inference.

Trace 1 (real Dispatcher) uses a REAL ``OpenCodeDispatcher`` instance wired to a
mock OpenCode HTTP server (the "external provider boundary"), and a mock AnyModel
catalog provider. This proves the request traverses the actual Dispatcher, not
a test double.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))
sys.path.insert(0, str(ROOT / "tests" / "opencode"))

from model_hub.anymodel_sync import (
    AnyModelCatalogSync,
    SyncResult,
    parse_anymodel_catalog_response,
)
from model_hub.catalog import (
    AVAILABILITY_ACTIVE,
    AVAILABILITY_INACTIVE,
    AVAILABILITY_UNKNOWN,
    ModelCatalog,
    ModelEntry,
)
from model_hub.pricing import price_decision
from model_hub.quotas import QUOTA_UNKNOWN
from model_hub.registry import HubRegistry, RegistryRecord

import dispatcher
from mock_opencode import MockOpenCodeServer, DEFAULT_FREE_MODELS, provider_payload


FIXED_NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)


class AnyModelSyncTests(unittest.TestCase):
    def _registry(self):
        return HubRegistry()

    def _catalog_payload(self):
        return {
            "source_endpoint": "https://anymodel.org/v1",
            "fetched_at": "2026-12-17T11:55:00Z",
            "models": [
                {"id": "am/nemotron-3.5-lightning-30b-a3b",
                 "active": True,
                 "billing_unit": "per_1m_tokens",
                 "input_coefficient": 0, "output_coefficient": 0},
                {"id": "am/nemotron-3-ultra-550b-a55b",
                 "active": True,
                 "billing_unit": "per_1m_tokens",
                 "input_coefficient": 0.1, "output_coefficient": 0.5},
            ],
        }

    def test_catalog_import(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        result = sync.sync(lambda: self._catalog_payload())
        self.assertIsInstance(result, SyncResult)
        self.assertEqual(result.imported, 2)
        self.assertIn("anymodel/am/nemotron-3.5-lightning-30b-a3b", reg.catalog)

    def test_resync_no_duplicates(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        sync.sync(lambda: self._catalog_payload())
        result2 = sync.sync(lambda: self._catalog_payload())
        self.assertEqual(result2.imported, 0)
        self.assertEqual(result2.updated, 2)
        self.assertEqual(reg.catalog.list_full_ids(),
                         ["anymodel/am/nemotron-3-ultra-550b-a55b",
                          "anymodel/am/nemotron-3.5-lightning-30b-a3b"])

    def test_update_price(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        sync.sync(lambda: self._catalog_payload())
        payload = self._catalog_payload()
        payload["models"][1]["input_coefficient"] = 0.2
        sync.sync(lambda: payload)
        entry = reg.catalog.get("anymodel/am/nemotron-3-ultra-550b-a55b")
        self.assertEqual(entry.input_price, 0.2)

    def test_unknown_price_denies_free_route(self):
        d = price_decision(None, None, free_route=True)
        self.assertFalse(d["allowed"])
        reg = self._registry()
        reg.register_model(RegistryRecord(
            provider="anymodel", model_id="m-unknown",
            input_price=None, output_price=None))
        entry = reg.catalog.get("anymodel/m-unknown")
        self.assertFalse(entry.price_known)
        self.assertIn(entry, reg.catalog.unknown_price_models())

    def test_stale_catalog_not_fabricated(self):
        # Stale/malformed source yields an unavailable result; no models deleted.
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        sync.sync(lambda: self._catalog_payload())
        before = set(reg.catalog.list_full_ids())
        result = sync.sync(lambda: "not json at all")
        self.assertTrue(result.unavailable or result.errors > 0)
        self.assertEqual(set(reg.catalog.list_full_ids()), before)

    def test_unavailable_api_does_not_delete(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        sync.sync(lambda: self._catalog_payload())
        before = set(reg.catalog.list_full_ids())

        def boom():
            raise RuntimeError("api down")
        result = sync.sync(boom)
        self.assertTrue(result.unavailable)
        self.assertEqual(set(reg.catalog.list_full_ids()), before)

    def test_partial_import_skips_bad_entries(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        payload = {
            "models": [
                {"id": "ok-model", "input_coefficient": 0, "output_coefficient": 0},
                {"no_id": "bad"},
                "not-a-dict",
            ]
        }
        result = sync.sync(lambda: payload)
        self.assertEqual(reg.catalog.list_full_ids(),
                         ["anymodel/ok-model"])

    def test_malformed_response_format(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        result = sync.sync(lambda: {"unexpected": True})
        self.assertTrue(result.unavailable)
        self.assertEqual(reg.catalog.list_full_ids(), [])

    def test_sync_reason_propagated(self):
        from provider_policy import CatalogError
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)

        def forbidden():
            raise CatalogError("account_blocked")
        result = sync.sync(forbidden)
        self.assertTrue(result.unavailable)
        self.assertEqual(result.reason, "account_blocked")
        # Existing models never deleted on a 403.
        self.assertEqual(reg.catalog.list_full_ids(), [])

    def test_catalog_error_reason_in_sync_to_dict(self):
        from provider_policy import CatalogError
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        result = sync.sync(lambda: (_ for _ in ()).throw(CatalogError("invalid_key")))
        d = result.to_dict()
        self.assertEqual(d["reason"], "invalid_key")
        self.assertTrue(d["unavailable"])

    def test_cloudflare_details_propagated_through_sync(self):
        from provider_policy import CatalogError
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)

        def cf_block():
            raise CatalogError(
                "cloudflare_browser_signature_banned",
                details={"error_code": 1010, "error_name": "browser_signature_banned",
                         "error_category": "access_denied", "retryable": False,
                         "ray_id": "cf-ray-123"},
            )

        result = sync.sync(cf_block)
        self.assertTrue(result.unavailable)
        self.assertEqual(result.reason, "cloudflare_browser_signature_banned")
        self.assertEqual(result.to_dict()["details"]["error_code"], 1010)
        self.assertEqual(result.to_dict()["details"]["ray_id"], "cf-ray-123")


class AnyModelMetadataPreservationTests(unittest.TestCase):
    """Phase C.1: full catalog metadata is preserved without fabrication."""

    def _registry(self):
        return HubRegistry()

    def _rich_payload(self):
        return {
            "source_endpoint": "https://anymodel.org/v1",
            "fetched_at": "2026-12-17T11:55:00Z",
            "models": [
                {
                    "id": "am/nemotron-3.5-lightning-30b-a3b",
                    "name": "Nemotron Lightning 30B",
                    "description": "Fast reasoning model",
                    "active": True,
                    "billing_unit": "per_1m_tokens",
                    "input_coefficient": 0,
                    "output_coefficient": 0,
                    "capabilities": ["text", "reranking", "embedding"],
                    "context_length": 32768,
                },
            ],
        }

    def test_metadata_preserved_on_import(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        result = sync.sync(lambda: self._rich_payload())
        self.assertEqual(result.imported, 1)
        fid = "anymodel/am/nemotron-3.5-lightning-30b-a3b"
        entry = reg.catalog.get(fid)
        self.assertEqual(entry.name, "Nemotron Lightning 30B")
        self.assertEqual(entry.description, "Fast reasoning model")
        self.assertEqual(entry.billing_unit, "per_1m_tokens")
        self.assertEqual(entry.context_length, 32768)
        self.assertIn("reranking", entry.capabilities)
        self.assertIn("embedding", entry.capabilities)

    def test_unknown_billing_unit_not_invented(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        payload = self._rich_payload()
        payload["models"][0]["billing_unit"] = "mystery_unit"
        sync.sync(lambda: payload)
        entry = reg.catalog.get("anymodel/am/nemotron-3.5-lightning-30b-a3b")
        self.assertIsNone(entry.billing_unit)

    def test_unknown_capability_filtered(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        payload = self._rich_payload()
        payload["models"][0]["capabilities"] = ["text", "not-a-real-cap", "reranking"]
        sync.sync(lambda: payload)
        entry = reg.catalog.get("anymodel/am/nemotron-3.5-lightning-30b-a3b")
        self.assertIn("reranking", entry.capabilities)
        self.assertNotIn("not-a-real-cap", entry.capabilities)

    def test_to_dict_excludes_no_secret_fields(self):
        # The catalog entry serialization must never include an api key or
        # bearer token. name/description/billing_unit are non-secret metadata.
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        sync.sync(lambda: self._rich_payload())
        entry = reg.catalog.get("anymodel/am/nemotron-3.5-lightning-30b-a3b")
        d = entry.to_dict()
        self.assertNotIn("api_key", d)
        self.assertNotIn("authorization", d)
        # Metadata is present.
        self.assertEqual(d["name"], "Nemotron Lightning 30B")
        self.assertEqual(d["billing_unit"], "per_1m_tokens")

    def test_resync_updates_metadata_without_duplicates(self):
        reg = self._registry()
        sync = AnyModelCatalogSync(reg)
        sync.sync(lambda: self._rich_payload())
        payload = self._rich_payload()
        payload["models"][0]["name"] = "Renamed Lightning"
        result = sync.sync(lambda: payload)
        self.assertEqual(result.imported, 0)
        self.assertEqual(result.updated, 1)
        entry = reg.catalog.get("anymodel/am/nemotron-3.5-lightning-30b-a3b")
        self.assertEqual(entry.name, "Renamed Lightning")


class RealDispatcherIntegrationTests(unittest.TestCase):
    """Real OpenCodeDispatcher with a mock OpenCode server at the boundary."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project = base / "project"
        self.project.mkdir()
        self.server = MockOpenCodeServer()
        self.client = dispatcher.OpenCodeClient(
            base_url=self.server.base_url, username="test-user",
            password="test-pass", timeout=5.0)
        self.disp = dispatcher.OpenCodeDispatcher(
            self.client, poll_interval=0.001, task_timeout=2.0,
            now=lambda: FIXED_NOW)

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def test_real_dispatcher_plan_and_dispatch(self):
        plan = self.disp.plan(
            "R1", "Ответь коротко", self.project, [self.project],
            requested_level=1)
        self.assertEqual(plan["status"], "READY")
        result = self.disp.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        # Request actually reached the mock OpenCode server (real Dispatcher).
        self.assertGreater(len(self.server.message_posts()), 0)
        for post in self.server.message_posts():
            self.assertEqual(post["body"]["model"]["providerID"], "opencode")

    def test_no_anymodel_without_catalog_means_opencode_only(self):
        # No AnyModel catalog provider injected => AnyModel never selected,
        # OpenCode free routing still works (no bypass, no paid fallback).
        plan = self.disp.plan(
            "R2", "Ответь коротко", self.project, [self.project],
            requested_level=1)
        for item in plan["roles"]:
            self.assertEqual(item["provider_id"], "opencode")

    def test_recursive_hub_provider_never_selected(self):
        # The dispatcher's supported providers are opencode/anymodel only;
        # a synthetic 'uatmodelhub' provider id can never be routed.
        self.assertNotIn("uatmodelhub", dispatcher.SUPPORTED_PROVIDERS)
        providers = self.server.providers_data
        ids = [p["id"] for p in providers.get("all", [])]
        self.assertNotIn("uatmodelhub", ids)


if __name__ == "__main__":
    unittest.main(verbosity=2)