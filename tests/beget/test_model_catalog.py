from __future__ import annotations

import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "beget"))
import model_catalog


class FakeResponse:
    def __init__(self, payload: bytes, url: str = model_catalog.API_URL):
        self.payload = payload
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.payload[:size]

    def geturl(self):
        return self.url


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None
        self.timeout = None

    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        if self.error:
            raise self.error
        return self.response


class BegetCatalogTests(unittest.TestCase):
    def payload(self, models):
        return json.dumps({"object": "list", "data": models}).encode()

    def test_fetch_uses_only_fixed_https_get_and_bearer_header(self):
        opener = FakeOpener(FakeResponse(self.payload([
            {"id": "deepseek-v4-pro-0813", "object": "model", "owned_by": "beget"}
        ])))
        models = model_catalog.fetch_catalog("test-secret", opener=opener)
        self.assertEqual([item["id"] for item in models], ["deepseek-v4-pro-0813"])
        self.assertEqual(opener.request.full_url, model_catalog.API_URL)
        self.assertEqual(opener.request.get_method(), "GET")
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer test-secret")
        self.assertEqual(opener.timeout, model_catalog.DEFAULT_TIMEOUT_SECONDS)

    def test_missing_api_key_fails_before_network(self):
        opener = FakeOpener(FakeResponse(b"{}"))
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(model_catalog.CatalogError, "BEGET_API_KEY"):
                model_catalog.fetch_catalog(opener=opener)
        self.assertIsNone(opener.request)

    def test_api_key_with_header_newline_is_rejected(self):
        opener = FakeOpener(FakeResponse(self.payload([{"id": "x"}])))
        with self.assertRaisesRegex(model_catalog.CatalogError, "invalid characters"):
            model_catalog.fetch_catalog("bad\\nkey", opener=opener)
        self.assertIsNone(opener.request)

    def test_http_error_does_not_expose_response_body_or_key(self):
        error = urllib.error.HTTPError(model_catalog.API_URL, 401, "unauthorized", {}, io.BytesIO(b"secret body"))
        opener = FakeOpener(error=error)
        with self.assertRaises(model_catalog.CatalogError) as caught:
            model_catalog.fetch_catalog("sensitive-key", opener=opener)
        self.assertIn("HTTP 401", str(caught.exception))
        self.assertNotIn("secret body", str(caught.exception))
        self.assertNotIn("sensitive-key", str(caught.exception))

    def test_malformed_and_empty_catalogs_are_rejected(self):
        for payload in (b"[]", b'{"data": []}', b'{"data": "not-a-list"}', b"not-json"):
            opener = FakeOpener(FakeResponse(payload))
            with self.subTest(payload=payload), self.assertRaises(model_catalog.CatalogError):
                model_catalog.fetch_catalog("key", opener=opener)

    def test_duplicate_or_invalid_model_ids_are_rejected(self):
        for models in ([{"id": "x"}, {"id": "x"}], [{"id": " x "}], [{"id": ""}], [{}]):
            opener = FakeOpener(FakeResponse(self.payload(models)))
            with self.subTest(models=models), self.assertRaises(model_catalog.CatalogError):
                model_catalog.fetch_catalog("key", opener=opener)

    def test_oversized_response_is_rejected(self):
        payload = b"{" + (b" " * model_catalog.MAX_RESPONSE_BYTES) + b"}"
        opener = FakeOpener(FakeResponse(payload))
        with self.assertRaisesRegex(model_catalog.CatalogError, "2 MiB"):
            model_catalog.fetch_catalog("key", opener=opener)

    def test_redirect_to_other_host_is_rejected(self):
        opener = FakeOpener(FakeResponse(self.payload([{"id": "x"}]),
                                         url="https://attacker.example/models"))
        with self.assertRaisesRegex(model_catalog.CatalogError, "unexpected response URL"):
            model_catalog.fetch_catalog("key", opener=opener)

    def test_reconciliation_matches_exact_ids_without_enabling_execution(self):
        models = [{"id": "deepseek-v4-pro-0813"}, {"id": "embedding-model"}]
        config = {"role_candidates": {
            "coder": ["beget/deepseek-v4-pro-0813", "beget/not-present"],
            "architect": ["beget/deepseek-v4-pro-0813"],
        }}
        result = model_catalog.reconcile_candidates(models, config)
        self.assertEqual(len(result["matched_candidates"]), 1)
        self.assertEqual(result["matched_candidates"][0]["roles"], ["architect", "coder"])
        self.assertEqual(len(result["unmatched_candidates"]), 1)
        self.assertEqual(result["discovered_unassigned_model_ids"], ["embedding-model"])
        self.assertFalse(result["execution_enabled"])
        self.assertFalse(result["paid_models_enabled"])
        self.assertFalse(result["automatic_paid_fallback"])

    def test_snapshot_has_no_price_or_inference_claims(self):
        snapshot = model_catalog.build_snapshot([{"id": "model-a"}], {"role_candidates": {}})
        self.assertEqual(snapshot["discovered_model_count"], 1)
        self.assertFalse(any("price" in key for item in snapshot["models"] for key in item))
        self.assertIn("does not prove inference", " ".join(snapshot["notes"]))

    def test_invalid_timeout_and_routing_config_fail_closed(self):
        with self.assertRaises(model_catalog.CatalogError):
            model_catalog.fetch_catalog("key", timeout=0, opener=FakeOpener())
        with self.assertRaises(model_catalog.CatalogError):
            model_catalog.reconcile_candidates([], {"role_candidates": []})


if __name__ == "__main__":
    unittest.main()
