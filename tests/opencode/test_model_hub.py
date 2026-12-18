"""UAT Model Hub tests (catalog, providers, router, gateway, SSRF, pricing).

Uses mocks only; no real inference or network calls.
"""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.catalog import (
    AVAILABILITY_ACTIVE,
    AVAILABILITY_INACTIVE,
    VERIFICATION_VERIFIED,
    ModelCatalog,
    ModelEntry,
)
from model_hub.gateway import (
    GatewayError,
    ModelNotFound,
    OpenAICompatibleGateway,
    PolicyDenied,
    StreamChunk,
    Unauthorized,
    sse_encode,
)
from model_hub.pricing import price_decision
from model_hub.providers import (
    ProviderAdapter,
    ProviderRegistry,
    is_private_host,
    validate_upstream_url,
)
from model_hub.quotas import (
    QUOTA_EXHAUSTED,
    QUOTA_UNKNOWN,
    QuotaRecord,
    evaluate_quota,
    quota_blocks,
)
from model_hub.health import HealthSnapshot, evaluate_availability
from model_hub.registry import HubRegistry, RegistryRecord
from model_hub.router import HubRouter, RouteResult
from team_switch import BEGET_PROFILE, FREE_PROFILE, FREE_AUDITOR


def make_entry(provider="opencode", model_id="x-free", *, inp=0.0, out=0.0,
               active=True, verified=True, caps=None, currency="USD",
               quota="AVAILABLE"):
    return ModelEntry(
        provider=provider, model_id=model_id,
        input_price=inp, output_price=out, currency=currency,
        availability=AVAILABILITY_ACTIVE if active else AVAILABILITY_INACTIVE,
        verification_status=VERIFICATION_VERIFIED if verified else "UNVERIFIED",
        quota_status=quota,
        capabilities=frozenset(caps or []),
        source="test",
    )


class CatalogTests(unittest.TestCase):
    def test_catalog_registration_and_fields(self):
        c = ModelCatalog()
        e = make_entry(model_id="m1", inp=None, out=None)
        c.add(e)
        self.assertEqual(c.list_full_ids(), ["opencode/m1"])
        self.assertIn("opencode/m1", c)
        self.assertFalse(c.get("opencode/m1").price_known)
        self.assertEqual(c.unknown_price_models(), [c.get("opencode/m1")])

    def test_free_and_paid_split(self):
        c = ModelCatalog()
        c.add(make_entry(model_id="free-a"))
        c.add(make_entry(model_id="paid-b", inp=1.0, out=2.0))
        c.add(make_entry(model_id="unknown-c", inp=None, out=None))
        self.assertEqual([e.model_id for e in c.free_models()], ["free-a"])
        self.assertEqual([e.model_id for e in c.paid_models()], ["paid-b"])
        self.assertEqual([e.model_id for e in c.unknown_price_models()], ["unknown-c"])

    def test_invalid_price_rejected(self):
        with self.assertRaises(Exception):
            ModelEntry(provider="p", model_id="m", input_price=-1, output_price=0)


class ProviderTests(unittest.TestCase):
    def test_registration_and_key_never_exposed(self):
        reg = ProviderRegistry()
        a = ProviderAdapter(name="anymodel", base_url="https://anymodel.org/v1",
                            api_key_resolver=lambda: "sk-secret")
        reg.register(a)
        rendered = json.dumps(reg.list(), ensure_ascii=False)
        self.assertNotIn("sk-secret", rendered)
        self.assertNotIn("api_key", rendered)
        self.assertEqual(reg.names(), ["anymodel"])

    def test_ssrf_blocked(self):
        for bad in ("http://127.0.0.1/v1", "https://localhost/v1", "https://10.0.0.1/v1",
                    "https://192.168.1.1/v1", "https://169.254.169.254/v1"):
            with self.assertRaises(Exception):
                validate_upstream_url(bad)
        self.assertTrue(is_private_host("127.0.0.1"))
        self.assertTrue(is_private_host("10.0.0.5"))
        self.assertFalse(is_private_host("anymodel.org"))

    def test_untrusted_https_blocked_by_default(self):
        # allow_any_https=False => only trusted endpoints accepted.
        with self.assertRaises(Exception):
            validate_upstream_url("https://evil.example/v1")
        # But allowed explicitly when operator opts in for a public host.
        self.assertEqual(
            validate_upstream_url("https://openrouter.ai/api/v1", allow_any_https=True),
            "https://openrouter.ai/api/v1",
        )


class PricingTests(unittest.TestCase):
    def test_unknown_price_denies_free_route(self):
        d = price_decision(None, None, free_route=True)
        self.assertEqual(d["status"], "UNKNOWN")
        self.assertFalse(d["allowed"])

    def test_zero_price_is_free(self):
        d = price_decision(0.0, 0.0)
        self.assertEqual(d["status"], "FREE")
        self.assertTrue(d["free"])

    def test_paid_denied_on_free_route(self):
        d = price_decision(1.0, 2.0, free_route=True)
        self.assertEqual(d["status"], "PAID")
        self.assertFalse(d["allowed"])


class QuotaTests(unittest.TestCase):
    def test_unknown_not_available(self):
        self.assertEqual(evaluate_quota(None), QUOTA_UNKNOWN)
        self.assertTrue(quota_blocks(QUOTA_UNKNOWN))
        rec = QuotaRecord(state=QUOTA_UNKNOWN, source="s", checked_at=0.0)
        self.assertEqual(evaluate_quota(rec), QUOTA_UNKNOWN)

    def test_exhausted_blocks(self):
        rec = QuotaRecord(state=QUOTA_EXHAUSTED, source="s", checked_at=0.0)
        self.assertEqual(evaluate_quota(rec), QUOTA_EXHAUSTED)
        self.assertTrue(quota_blocks(evaluate_quota(rec)))


class RegistryTests(unittest.TestCase):
    def test_register_and_update(self):
        h = HubRegistry()
        rec = RegistryRecord(provider="p", model_id="m", input_price=0.0, output_price=0.0)
        h.register_model(rec)
        self.assertIn("p/m", h.catalog)
        h.update_model("p/m", availability=AVAILABILITY_INACTIVE)
        self.assertEqual(h.catalog.get("p/m").availability, AVAILABILITY_INACTIVE)

    def test_ingest_catalog_dict(self):
        h = HubRegistry()
        n = h.ingest_catalog_dict({
            "opencode": {"a-free": {"input_price": 0.0, "output_price": 0.0}},
        })
        self.assertEqual(n, 1)
        self.assertIn("opencode/a-free", h.catalog)


class HealthTests(unittest.TestCase):
    def test_availability_status(self):
        snap = HealthSnapshot(model_id="m", available=True, checked_at=0.0)
        from model_hub.health import AVAILABILITY_ACTIVE
        self.assertEqual(evaluate_availability(snap, now=lambda: 1.0), AVAILABILITY_ACTIVE)
        self.assertEqual(evaluate_availability(None, now=lambda: 1.0), "UNKNOWN")


class RouterTests(unittest.TestCase):
    def _router(self, *, quotas=None, health=None):
        c = ModelCatalog()
        c.add(make_entry(model_id="free-a"))
        c.add(make_entry(model_id="paid-b", inp=1.0, out=2.0))
        c.add(make_entry(provider="anymodel", model_id="am/z", inp=0.0, out=0.0))
        return HubRouter(c, quotas=quotas or {}, health=health or {}), c

    def test_manual_selection(self):
        r, _ = self._router()
        res = r.select_manual("opencode/free-a")
        self.assertEqual(res.status, "READY")
        self.assertTrue(res.free)

    def test_paid_requires_authorization(self):
        r, _ = self._router()
        res = r.select_manual("opencode/paid-b", authorize_paid=False)
        self.assertEqual(res.status, "HOLD")
        self.assertIn("paid_requires_authorization", res.reason)
        # With authorization and verified model, allowed.
        res2 = r.select_manual("opencode/paid-b", authorize_paid=True)
        self.assertEqual(res2.status, "READY")
        self.assertTrue(res2.paid_authorized)

    def test_unknown_price_blocks(self):
        r, c = self._router()
        c.add(make_entry(model_id="unknown-d", inp=None, out=None))
        res = r.select_manual("opencode/unknown-d")
        self.assertEqual(res.status, "HOLD")
        self.assertIn("unknown_price", res.reason)

    def test_unavailable_provider_blocks(self):
        r, c = self._router()
        c.add(make_entry(model_id="gone", active=False))
        res = r.select_manual("opencode/gone")
        self.assertEqual(res.status, "HOLD")

    def test_quota_unknown_blocks(self):
        r, _ = self._router(quotas={
            "opencode": QuotaRecord(state=QUOTA_UNKNOWN, source="s", checked_at=0.0)
        })
        res = r.select_manual("opencode/free-a")
        self.assertEqual(res.status, "HOLD")
        self.assertIn("quota_unknown", res.reason)

    def test_no_auto_paid_fallback(self):
        # Exhausted free quota must NOT promote to a paid model.
        r, _ = self._router(quotas={
            "opencode": QuotaRecord(state=QUOTA_EXHAUSTED, source="s", checked_at=0.0)
        })
        res = r.select_manual("opencode/free-a")
        self.assertEqual(res.status, "HOLD")
        self.assertIsNone(res.model_id)

    def test_free_filter_capability_matching(self):
        r, c = self._router()
        c.add(make_entry(model_id="tool-model", caps=["tools"]))
        res = r.route_free(capabilities=frozenset({"tools"}))
        self.assertEqual(res.status, "READY")
        self.assertEqual(res.full_id, "opencode/tool-model")

    def test_level_routing_preserves_free5_beget6(self):
        from team_switch import load_dual_profiles_file
        dual_path = ROOT / "config" / "dual-team-profiles.json"
        profiles = load_dual_profiles_file(dual_path)
        self.assertEqual(profiles[FREE_PROFILE]["max_level"], 5)
        self.assertEqual(profiles[BEGET_PROFILE]["max_level"], 6)
        self.assertEqual(profiles[FREE_PROFILE]["auditor"], FREE_AUDITOR)
        self.assertEqual(profiles[BEGET_PROFILE]["auditor"], FREE_AUDITOR)


class GatewayTests(unittest.TestCase):
    def _gateway(self, *, authorize=None, transport=None, allow_paid=False):
        c = ModelCatalog()
        c.add(make_entry(model_id="free-a"))
        c.add(make_entry(model_id="paid-b", inp=1.0, out=2.0))
        reg = ProviderRegistry()
        reg.register(ProviderAdapter(name="opencode", base_url="https://anymodel.org/v1",
                                     api_key_resolver=lambda: "k"))
        r = HubRouter(c)
        gw = OpenAICompatibleGateway(c, reg, r, authorize_token=authorize,
                                     transport=transport, allow_paid_execution=allow_paid)
        return gw

    def test_list_models(self):
        gw = self._gateway()
        out = gw.list_models()
        self.assertEqual(out["object"], "list")
        ids = {m["id"] for m in out["data"]}
        self.assertIn("opencode/free-a", ids)

    def test_unauthorized(self):
        gw = self._gateway(authorize=lambda t: False)
        with self.assertRaises(Unauthorized):
            gw.chat_completions({"model": "opencode/free-a"},
                                authorization="Bearer bad")

    def test_model_not_found(self):
        gw = self._gateway()
        with self.assertRaises(ModelNotFound):
            gw.chat_completions({"model": "opencode/nope"})

    def test_paid_denied_without_authorization(self):
        gw = self._gateway()
        with self.assertRaises(PolicyDenied):
            gw.chat_completions({"model": "opencode/paid-b"})

    def test_upstream_transform(self):
        def transport(adapter, payload, timeout):
            return {"id": "id1", "object": "chat.completion",
                    "created": 1, "model": "free-a",
                    "choices": [{"message": {"role": "assistant", "content": "hi"}}],
                    "usage": None}
        gw = self._gateway(transport=transport)
        out = gw.chat_completions({"model": "opencode/free-a",
                                    "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(out["model"], "opencode/free-a")
        self.assertEqual(out["choices"][0]["message"]["content"], "hi")

    def test_streaming(self):
        def transport(adapter, payload, timeout):
            return {"id": "id1", "object": "chat.completion", "created": 1,
                    "model": "free-a",
                    "choices": [{"delta": {"content": "hi"}, "message": {"content": "hi"}}],
                    "usage": None}
        gw = self._gateway(transport=transport)
        chunks = gw.stream_chat_completions(
            {"model": "opencode/free-a",
             "messages": [{"role": "user", "content": "x"}], "stream": True})
        self.assertTrue(chunks)
        body = sse_encode(chunks)
        self.assertIn("data:", body)
        # Emits a terminal finish chunk.
        self.assertTrue(any("finish_reason" in c.data.get("choices", [{}])[0].get("delta", {})
                            or "finish_reason" in str(c.data) for c in chunks))

    def test_no_transport_raises(self):
        gw = self._gateway()
        with self.assertRaises(GatewayError):
            gw.chat_completions({"model": "opencode/free-a"})


if __name__ == "__main__":
    unittest.main(verbosity=2)