"""Unit tests for provider/pricing admission (fail-closed, no network)."""
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

import provider_policy as pp

FIXED_NOW = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
FRESH_AT = "2026-12-17T11:55:00Z"
ENDPOINT = "https://anymodel.org/v1"
LIGHTNING = "anymodel/am/nemotron-3.5-lightning-30b-a3b"
ULTRA = "anymodel/am/nemotron-3-ultra-550b-a55b"
LAGUNA = "anymodel/am/laguna-xs-2.1"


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


def admit(model_id, raw_catalog, *, active=None, now=FIXED_NOW, policy=None):
    catalog = None
    error = None
    if raw_catalog is not None:
        try:
            catalog = pp.validate_anymodel_catalog(raw_catalog, now=now)
        except pp.CatalogError as exc:
            error = exc.reason
    return pp.evaluate_admission(
        model_id,
        policy=policy if policy is not None else policy_with_verified(),
        active_models=active,
        catalog=catalog,
        catalog_error=error,
        now=now,
    )


VERIFIED_ALL = [
    "am/nemotron-3.5-lightning-30b-a3b",
    "am/nemotron-3-ultra-550b-a55b",
    "am/laguna-xs-2.1",
]


def policy_with_verified(models=VERIFIED_ALL):
    return {
        "provider_policy": {
            "anymodel": {
                "inference_verified_models": list(models),
            }
        }
    }


class CatalogValidationTests(unittest.TestCase):
    def test_valid_catalog_and_active_verified_zero_price_allowed(self):
        catalog = pp.validate_anymodel_catalog(make_catalog(), now=FIXED_NOW)
        self.assertIn("am/nemotron-3.5-lightning-30b-a3b", catalog.entries)
        decision = pp.evaluate_admission(
            LIGHTNING,
            policy=policy_with_verified(),
            active_models={LIGHTNING},
            catalog=catalog,
            now=FIXED_NOW,
        )
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "anymodel_verified_zero_price")
        self.assertEqual(decision.pricing_status, "verified_zero_price")

    def test_catalog_dict_models_shape_is_supported(self):
        raw = {
            "source_endpoint": ENDPOINT,
            "fetched_at": FRESH_AT,
            "models": {
                "am/laguna-xs-2.1": {
                    "status": "active",
                    "pricing": {"unit": "per_1m_tokens", "input": 0, "output": 0},
                }
            },
        }
        catalog = pp.validate_anymodel_catalog(raw, now=FIXED_NOW)
        decision = pp.evaluate_anymodel_admission(
            LAGUNA,
            catalog=catalog,
            active_models={LAGUNA},
            inference_verified_models={"am/laguna-xs-2.1"},
            now=FIXED_NOW,
        )
        self.assertTrue(decision.allowed)

    def test_untrusted_endpoint_denied(self):
        with self.assertRaises(pp.CatalogError) as ctx:
            pp.validate_anymodel_catalog(
                make_catalog(endpoint="https://evil.example/v1"), now=FIXED_NOW
            )
        self.assertEqual(ctx.exception.reason, "catalog_untrusted_endpoint")
        decision = admit(LIGHTNING, make_catalog(endpoint="https://evil.example/v1"), active={LIGHTNING})
        self.assertFalse(decision.allowed)
        self.assertIn("untrusted_endpoint", decision.reason)

    def test_stale_catalog_denied(self):
        stale = make_catalog(fetched_at="2026-12-17T00:00:00Z")
        decision = admit(LIGHTNING, stale, active={LIGHTNING})
        self.assertFalse(decision.allowed)
        self.assertIn("stale", decision.reason)
        with self.assertRaises(pp.CatalogError) as ctx:
            pp.validate_anymodel_catalog(stale, now=FIXED_NOW)
        self.assertEqual(ctx.exception.reason, "catalog_stale")

    def test_malformed_catalog_denied(self):
        malformed_cases = [
            None,
            [],
            {"fetched_at": FRESH_AT, "models": []},
            {"source_endpoint": ENDPOINT, "fetched_at": FRESH_AT, "models": "bad"},
            {"source_endpoint": ENDPOINT, "fetched_at": FRESH_AT, "models": [{"id": "x"}]},
            {"source_endpoint": ENDPOINT, "fetched_at": "not-a-date", "models": []},
            {"source_endpoint": ENDPOINT, "fetched_at": FRESH_AT, "models": []},
        ]
        for raw in malformed_cases:
            with self.subTest(raw=raw):
                with self.assertRaises(pp.CatalogError) as ctx:
                    pp.validate_anymodel_catalog(raw, now=FIXED_NOW)
                self.assertIn(
                    ctx.exception.reason,
                    {"catalog_malformed", "catalog_untrusted_endpoint"},
                )

    def test_invalid_billing_unit_denied(self):
        raw = make_catalog([entry("am/laguna-xs-2.1", unit="mystery")])
        with self.assertRaises(pp.CatalogError) as ctx:
            pp.validate_anymodel_catalog(raw, now=FIXED_NOW)
        self.assertEqual(ctx.exception.reason, "billing_unit_invalid")
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)

    def test_duplicate_model_ids_malformed(self):
        raw = make_catalog([
            entry("am/laguna-xs-2.1"),
            entry("am/laguna-xs-2.1"),
        ])
        with self.assertRaises(pp.CatalogError) as ctx:
            pp.validate_anymodel_catalog(raw, now=FIXED_NOW)
        self.assertEqual(ctx.exception.reason, "catalog_malformed")


class AdmissionTests(unittest.TestCase):
    def test_inactive_catalog_entry_denied(self):
        raw = make_catalog([entry("am/laguna-xs-2.1", active=False)])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_model_inactive")

    def test_inactive_runtime_denied(self):
        decision = admit(LIGHTNING, make_catalog(), active=set())
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_runtime_unknown")

    def test_unknown_model_denied(self):
        decision = admit(
            "anymodel/am/unknown-model", make_catalog(), active={"anymodel/am/unknown-model"}
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_model_unknown")

    def test_unknown_price_missing_coefficients_denied(self):
        model = "am/laguna-xs-2.1"
        raw = make_catalog([
            {
                "id": model,
                "active": True,
                "billing_unit": "per_1m_tokens",
            }
        ])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_price_unknown")

    def test_unknown_price_non_numeric_denied(self):
        model = "am/laguna-xs-2.1"
        raw = make_catalog([
            {
                "id": model,
                "active": True,
                "billing_unit": "per_1m_tokens",
                "input_coefficient": "free",
                "output_coefficient": 0,
            }
        ])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_price_unknown")

    def test_nonzero_input_price_denied(self):
        raw = make_catalog([entry("am/laguna-xs-2.1", inp=0.5, out=0)])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_price_nonzero")

    def test_nonzero_output_price_denied(self):
        raw = make_catalog([entry("am/laguna-xs-2.1", inp=0, out=2)])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_price_nonzero")

    def test_negative_price_denied_as_unknown(self):
        raw = make_catalog([entry("am/laguna-xs-2.1", inp=-1, out=0)])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)

    def test_provider_mismatch_and_unknown_provider_denied(self):
        parsed = pp.evaluate_anymodel_admission(
            "opencode/deepseek-v4.1-flash-free",
            catalog=pp.validate_anymodel_catalog(make_catalog(), now=FIXED_NOW),
            active_models={"opencode/deepseek-v4.1-flash-free"},
            now=FIXED_NOW,
        )
        self.assertFalse(parsed.allowed)
        self.assertEqual(parsed.reason, "denied_provider_mismatch")

        for model in ("beget/claude-opus-5.5", "other/x-free", "anymodel/auto"):
            with self.subTest(model=model):
                decision = admit(model, make_catalog(), active={model})
                self.assertFalse(decision.allowed)
        indeed_unknown = admit("beget/claude-opus-5.5", make_catalog(), active={"beget/claude-opus-5.5"})
        self.assertEqual(indeed_unknown.reason, "denied_unknown_provider")

    def test_anymodel_router_auto_denied(self):
        decision = admit("anymodel/auto", make_catalog(), active={"anymodel/auto"})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_router_forbidden")

    def test_inference_unverified_model_denied(self):
        raw = make_catalog([entry("am/laguna-xs-2.1")])
        decision = admit(
            LAGUNA,
            raw,
            active={LAGUNA},
            policy=policy_with_verified(["am/nemotron-3.5-lightning-30b-a3b"]),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(
            decision.reason, "denied_anymodel_inference_unverified"
        )

    def test_missing_inference_allowlist_denies_by_default(self):
        decision = admit(LIGHTNING, make_catalog(), active={LIGHTNING}, policy={})
        self.assertFalse(decision.allowed)
        self.assertEqual(
            decision.reason, "denied_anymodel_inference_unverified"
        )

    def test_missing_catalog_denied(self):
        decision = admit(LIGHTNING, None, active={LIGHTNING})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_catalog_missing")

    def test_opencode_free_routing_unchanged(self):
        decision = pp.evaluate_admission(
            "opencode/deepseek-v4.1-flash-free",
            policy={},
            active_models={"opencode/deepseek-v4.1-flash-free"},
        )
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.pricing_status, "verified_free")
        denied = pp.evaluate_admission("opencode/big-pickle", policy={})
        self.assertFalse(denied.allowed)
        denied_beget = pp.evaluate_admission("beget/claude-opus-5.5", policy={})
        self.assertFalse(denied_beget.allowed)

    def test_name_does_not_imply_free(self):
        raw = make_catalog([entry("am/laguna-xs-2.1", inp=1, out=1)])
        decision = admit(LAGUNA, raw, active={LAGUNA})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "denied_anymodel_price_nonzero")


class ClientTests(unittest.TestCase):
    def test_missing_api_key_denied_without_secret(self):
        client = pp.AnyModelCatalogClient(env={})
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        self.assertEqual(ctx.exception.reason, "api_key_missing")
        self.assertNotIn("ANYMODEL_API_KEY", repr(client))

    def test_api_unavailable_denied(self):
        def failing_transport(method, url, headers, body, timeout):
            raise OSError("network down")

        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"}, transport=failing_transport
        )
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        self.assertEqual(ctx.exception.reason, "network_error")
        self.assertNotIn("dummy-test-key", str(ctx.exception))
        self.assertNotIn("dummy-test-key", repr(client))

        def http_503(method, url, headers, body, timeout):
            return 503, b""

        client2 = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"}, transport=http_503
        )
        with self.assertRaises(pp.CatalogError) as ctx2:
            client2.fetch_raw()
        self.assertEqual(ctx2.exception.reason, "catalog_unavailable")

    def _transport_with_status(self, status, body=b""):
        def transport(method, url, headers, body_, timeout):
            return status, body
        return transport

    def _reason_for(self, status, body=b""):
        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"},
            transport=self._transport_with_status(status, body),
        )
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        return ctx.exception.reason

    def test_http_401_classified_invalid_key(self):
        self.assertEqual(self._reason_for(401, b""), "invalid_key")

    def test_http_403_blocked(self):
        reason = self._reason_for(403, b'{"error": "account is blocked"}')
        self.assertEqual(reason, "account_blocked")

    def test_http_403_inactive(self):
        reason = self._reason_for(403, b'{"error": "account is inactive"}')
        self.assertEqual(reason, "account_inactive")

    def test_http_403_under_review(self):
        reason = self._reason_for(403, b'{"error": "account is under review"}')
        self.assertEqual(reason, "account_under_review")

    def test_http_403_unknown_forbidden(self):
        reason = self._reason_for(403, b'{"error": "forbidden"}')
        self.assertEqual(reason, "forbidden_unknown")

    def test_http_404_classified(self):
        self.assertEqual(self._reason_for(404, b"not found"), "http_404")

    def test_http_429_classified_rate_limited(self):
        self.assertEqual(self._reason_for(429, b"too many requests"), "rate_limited")

    def test_cloudflare_1010_classified_before_generic_403(self):
        body = json.dumps({
            "error_code": 1010,
            "error_name": "browser_signature_banned",
            "error_category": "access_denied",
            "retryable": False,
            "owner_action_required": True,
            "ray_id": "cf-ray-1a2b3c4d5e6f",
        }).encode("utf-8")
        reason = self._reason_for(403, body)
        self.assertEqual(reason, "cloudflare_browser_signature_banned")

    def test_cloudflare_1010_not_misclassified_as_account_blocked(self):
        # Body contains both 'browser_signature_banned' AND the word 'blocked':
        # it must resolve to Cloudflare, never account_blocked.
        body = json.dumps({
            "error_code": 1010,
            "error_name": "browser_signature_banned",
            "message": "Access blocked by Cloudflare",
            "ray_id": "abc",
        }).encode("utf-8")
        reason = self._reason_for(403, body)
        self.assertEqual(reason, "cloudflare_browser_signature_banned")

    def test_cloudflare_1010_details_preserved(self):
        body_bytes = json.dumps({
            "error_code": 1010,
            "error_name": "browser_signature_banned",
            "error_category": "access_denied",
            "retryable": False,
            "owner_action_required": True,
            "ray_id": "cf-ray-1a2b3c4d5e6f",
        }).encode("utf-8")
        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"},
            transport=self._transport_with_status(403, body_bytes),
        )
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        self.assertEqual(ctx.exception.reason, "cloudflare_browser_signature_banned")
        details = ctx.exception.details
        self.assertIsNotNone(details)
        self.assertEqual(details.get("error_code"), 1010)
        self.assertEqual(details.get("error_name"), "browser_signature_banned")
        self.assertEqual(details.get("error_category"), "access_denied")
        self.assertIs(details.get("retryable"), False)
        self.assertIs(details.get("owner_action_required"), True)
        self.assertEqual(details.get("ray_id"), "cf-ray-1a2b3c4d5e6f")

    def test_cloudflare_details_never_leak_secret(self):
        # The API key secret lives in non-allowlisted body fields; the details
        # extraction must only surface the fixed Cloudflare-safe field set.
        body_bytes = json.dumps({
            "error_code": 1010,
            "error_name": "browser_signature_banned",
            "ray_id": "cf-ray-1a2b3c4d5e6f",
            "api_key": "dummy-test-key",
            "authorization": "Bearer dummy-test-key",
        }).encode("utf-8")
        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"},
            transport=self._transport_with_status(403, body_bytes),
        )
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        rendered = json.dumps(ctx.exception.details or {})
        self.assertNotIn("dummy-test-key", rendered)
        self.assertNotIn("authorization", rendered)
        self.assertNotIn("dummy-test-key", str(ctx.exception))
        self.assertNotIn("dummy-test-key", repr(client))

    def test_no_retry_on_cloudflare_403(self):
        calls = {"n": 0}

        def transport(method, url, headers, body, timeout):
            calls["n"] += 1
            return 403, json.dumps({
                "error_code": 1010,
                "error_name": "browser_signature_banned",
                "retryable": False,
            }).encode("utf-8")

        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"}, transport=transport
        )
        with self.assertRaises(pp.CatalogError):
            client.fetch_raw()
        # A non-retryable Cloudflare 403 must trigger exactly one request.
        self.assertEqual(calls["n"], 1)

    def test_error_reason_never_leaks_secret(self):
        # The 403 body may contain arbitrary text; the key must never leak.
        reason = self._reason_for(403, b'{"error": "account blocked", "key": "dummy-test-key"}')
        self.assertEqual(reason, "account_blocked")
        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"},
            transport=self._transport_with_status(403, b'{"error": "blocked secret"}'),
        )
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        self.assertNotIn("dummy-test-key", str(ctx.exception))
        self.assertNotIn("dummy-test-key", repr(client))

    def test_transport_success_validates_catalog(self):
        payload = json.dumps(make_catalog()).encode("utf-8")
        captured = {}

        def transport(method, url, headers, body, timeout):
            captured["method"] = method
            captured["url"] = url
            captured["auth"] = headers.get("Authorization")
            return 200, payload

        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"}, transport=transport
        )
        catalog = client.fetch(now=FIXED_NOW)
        self.assertIn("am/nemotron-3.5-lightning-30b-a3b", catalog.entries)
        self.assertEqual(captured["method"], "GET")
        self.assertEqual(captured["url"], "https://anymodel.org/v1/models")
        self.assertEqual(captured["auth"], "Bearer dummy-test-key")

    def test_malformed_transport_json_denied(self):
        client = pp.AnyModelCatalogClient(
            env={"ANYMODEL_API_KEY": "dummy-test-key"},
            transport=lambda *a: (200, b"not-json"),
        )
        with self.assertRaises(pp.CatalogError) as ctx:
            client.fetch_raw()
        self.assertEqual(ctx.exception.reason, "catalog_malformed")


class DiagnosticsTests(unittest.TestCase):
    def test_diagnostics_contains_no_secrets(self):
        import os

        key = "sk-super-secret-diagnostic-key"
        previous = os.environ.get("ANYMODEL_API_KEY")
        os.environ["ANYMODEL_API_KEY"] = key
        try:
            catalog = pp.validate_anymodel_catalog(make_catalog(), now=FIXED_NOW)
            policy = {
                "role_candidates": {"qa": [LIGHTNING, "opencode/flint-v1.1-free"]},
                "paid_models_enabled": False,
                "automatic_paid_fallback": False,
                "provider_policy": {
                    "anymodel": {
                        "inference_verified_models": [
                            "am/nemotron-3.5-lightning-30b-a3b"
                        ]
                    }
                },
            }
            diag = pp.safe_model_diagnostics(
                policy,
                active_models={LIGHTNING},
                catalog=catalog,
                now=FIXED_NOW,
            )
            rendered = json.dumps(diag, ensure_ascii=False)
            self.assertNotIn(key, rendered)
            self.assertTrue(diag["provider_policy"]["anymodel"]["api_key_configured"])
            qa = diag["roles"]["qa"]
            self.assertTrue(qa[0]["admitted"])
            self.assertEqual(qa[0]["reason"], "anymodel_verified_zero_price")
        finally:
            if previous is None:
                os.environ.pop("ANYMODEL_API_KEY", None)
            else:
                os.environ["ANYMODEL_API_KEY"] = previous


if __name__ == "__main__":
    unittest.main()
