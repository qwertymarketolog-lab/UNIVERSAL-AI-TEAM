"""Three-provider switch tests: UAT-OPENCODE / UAT-ANYMODEL / UAT-BEGET.

Verifies:
- AnyModel is a registered, independent provider (never merged with OpenCode).
- Explicit provider selection resolves correctly.
- AnyModel admission delegates to the canonical gate (zero price + fresh
  catalog + active/inference-verified runtime only).
- stale / unknown-price / paid AnyModel models are blocked.
- Beget is not an automatic fallback and stays plan-only without approval.
- FREE-5 / BEGET-6 role-to-model mapping is preserved.
- No secrets are emitted.

No real API calls; the catalog and runtime are provided as mocks.
"""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

import provider_policy
from provider_switch import (
    PROVIDER_ANYMODEL,
    PROVIDER_BEGET,
    PROVIDER_OPENCODE,
    ProviderSwitchError,
    describe_providers,
    is_independent_provider,
    low_level_provider,
    resolve_provider,
    select_provider_route,
    team_for_provider,
)
from team_switch import (
    BEGET_PROFILE,
    FREE_PROFILE,
    FREE_AUDITOR,
)

ROUTING_CONFIG = json.loads(
    (ROOT / "config" / "model-routing.json").read_text(encoding="utf-8")
)


def fresh_catalog(entries):
    return provider_policy.AnyModelCatalog(
        source_endpoint="https://anymodel.org/v1",
        fetched_at=datetime.now(timezone.utc),
        entries=entries,
    )


class RegistrationTests(unittest.TestCase):
    def test_anymodel_registered_and_independent(self):
        providers = {p["provider"] for p in describe_providers()}
        self.assertEqual(
            providers,
            {PROVIDER_OPENCODE, PROVIDER_ANYMODEL, PROVIDER_BEGET},
        )
        anymodel = next(
            p for p in describe_providers() if p["provider"] == PROVIDER_ANYMODEL
        )
        self.assertTrue(anymodel["independent"])
        self.assertIsNone(anymodel["team_profile"])
        self.assertEqual(anymodel["low_level"], "anymodel")

    def test_opencode_and_anymodel_not_merged(self):
        self.assertNotEqual(PROVIDER_OPENCODE, PROVIDER_ANYMODEL)
        self.assertEqual(len(describe_providers()), 3)
        self.assertIsNone(team_for_provider(PROVIDER_ANYMODEL))
        self.assertEqual(team_for_provider(PROVIDER_OPENCODE), FREE_PROFILE)
        self.assertEqual(team_for_provider(PROVIDER_BEGET), BEGET_PROFILE)

    def test_low_level_mapping(self):
        self.assertEqual(low_level_provider(PROVIDER_OPENCODE), "opencode")
        self.assertEqual(low_level_provider(PROVIDER_ANYMODEL), "anymodel")
        self.assertEqual(low_level_provider(PROVIDER_BEGET), "beget")

    def test_auditor_is_free_nemotron_in_all_providers(self):
        for p in describe_providers():
            self.assertEqual(p["auditor"], FREE_AUDITOR)


class SelectionTests(unittest.TestCase):
    def test_resolve_commands(self):
        self.assertEqual(resolve_provider("/uat-opencode"), PROVIDER_OPENCODE)
        self.assertEqual(resolve_provider("uat-opencode"), PROVIDER_OPENCODE)
        self.assertEqual(resolve_provider("/uat-anymodel"), PROVIDER_ANYMODEL)
        self.assertEqual(resolve_provider("/uat-beget"), PROVIDER_BEGET)
        self.assertEqual(resolve_provider("UAT-BEGET-6"), PROVIDER_BEGET)

    def test_unknown_provider_blocked(self):
        for bad in ("", "mystery", "uat-other", None):
            with self.assertRaises(ProviderSwitchError):
                resolve_provider(bad)

    def test_independent_flag(self):
        self.assertFalse(is_independent_provider(PROVIDER_OPENCODE))
        self.assertTrue(is_independent_provider(PROVIDER_ANYMODEL))
        self.assertFalse(is_independent_provider(PROVIDER_BEGET))


class AnyModelAdmissionTests(unittest.TestCase):
    def _route(self, *, entries=None, catalog=None, catalog_error=None,
               runtime=None, active=None):
        # Mirror the canonical gate's inputs.
        policy = ROUTING_CONFIG
        if catalog is None and entries is not None:
            catalog = fresh_catalog(entries)
        if runtime is None and active is not None:
            runtime = {m: {"active": True} for m in active}
        return select_provider_route(
            PROVIDER_ANYMODEL,
            task="Ответь коротко",
            routing_config=policy,
            runtime=runtime,
            anymodel_catalog=catalog,
            anymodel_catalog_error=catalog_error,
        )

    def test_zero_price_active_verified_runtime_admitted(self):
        entry = provider_policy.AnyModelEntry(
            model_id="am/nemotron-3.5-lightning-30b-a3b", active=True,
            billing_unit="per_1m_tokens", input_coefficient=0.0,
            output_coefficient=0.0,
        )
        route = self._route(
            entries={"am/nemotron-3.5-lightning-30b-a3b": entry},
            active=["anymodel/am/nemotron-3.5-lightning-30b-a3b"],
        )
        self.assertIn(
            "anymodel/am/nemotron-3.5-lightning-30b-a3b",
            route["admitted_anymodel_models"],
        )

    def test_stale_catalog_blocks(self):
        entry = provider_policy.AnyModelEntry(
            model_id="am/nemotron-3.5-lightning-30b-a3b", active=True,
            billing_unit="per_1m_tokens", input_coefficient=0.0,
            output_coefficient=0.0,
        )
        stale = provider_policy.AnyModelCatalog(
            source_endpoint="https://anymodel.org/v1",
            fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            entries={"am/nemotron-3.5-lightning-30b-a3b": entry},
        )
        route = self._route(
            catalog=stale,
            active=["anymodel/am/nemotron-3.5-lightning-30b-a3b"],
        )
        self.assertEqual(route["admitted_anymodel_models"], [])

    def test_unknown_price_blocks(self):
        entry = provider_policy.AnyModelEntry(
            model_id="am/nemotron-3.5-lightning-30b-a3b", active=True,
            billing_unit="per_1m_tokens", input_coefficient=None,
            output_coefficient=None,
        )
        route = self._route(
            entries={"am/nemotron-3.5-lightning-30b-a3b": entry},
            active=["anymodel/am/nemotron-3.5-lightning-30b-a3b"],
        )
        self.assertEqual(route["admitted_anymodel_models"], [])

    def test_paid_nonzero_price_blocks(self):
        entry = provider_policy.AnyModelEntry(
            model_id="am/nemotron-3.5-lightning-30b-a3b", active=True,
            billing_unit="per_1m_tokens", input_coefficient=0.1,
            output_coefficient=0.0,
        )
        route = self._route(
            entries={"am/nemotron-3.5-lightning-30b-a3b": entry},
            active=["anymodel/am/nemotron-3.5-lightning-30b-a3b"],
        )
        self.assertEqual(route["admitted_anymodel_models"], [])

    def test_inactive_model_blocks(self):
        entry = provider_policy.AnyModelEntry(
            model_id="am/nemotron-3.5-lightning-30b-a3b", active=False,
            billing_unit="per_1m_tokens", input_coefficient=0.0,
            output_coefficient=0.0,
        )
        route = self._route(
            entries={"am/nemotron-3.5-lightning-30b-a3b": entry},
            active=["anymodel/am/nemotron-3.5-lightning-30b-a3b"],
        )
        self.assertEqual(route["admitted_anymodel_models"], [])

    def test_missing_catalog_blocks(self):
        route = self._route(
            catalog=None,
            catalog_error="catalog_missing",
            active=["anymodel/am/nemotron-3.5-lightning-30b-a3b"],
        )
        self.assertEqual(route["admitted_anymodel_models"], [])

    def test_inference_unverified_blocks(self):
        # Zero price + active, but model is not in inference_verified_models.
        entry = provider_policy.AnyModelEntry(
            model_id="am/nemotron-3-ultra-550b-a55b", active=True,
            billing_unit="per_1m_tokens", input_coefficient=0.0,
            output_coefficient=0.0,
        )
        route = self._route(
            entries={"am/nemotron-3-ultra-550b-a55b": entry},
            active=["anymodel/am/nemotron-3-ultra-550b-a55b"],
        )
        self.assertEqual(route["admitted_anymodel_models"], [])


class BegetAndSwitchTests(unittest.TestCase):
    def test_beget_plan_only_without_approval(self):
        route = select_provider_route(
            PROVIDER_BEGET, task="Fix function",
            routing_config=ROUTING_CONFIG, authorize_paid=False,
        )
        self.assertEqual(route["provider"], PROVIDER_BEGET)
        self.assertIs(route["paid_authorized"], False)
        self.assertEqual(route["status"], "PLAN_ONLY")

    def test_beget_not_automatic_fallback(self):
        # AnyModel is independent; there is no code path promoting free→paid.
        self.assertIsNone(team_for_provider(PROVIDER_ANYMODEL))
        self.assertFalse(
            any(p["paid_default"] for p in describe_providers()
                if p["provider"] == PROVIDER_ANYMODEL)
        )

    def test_role_to_model_mapping_preserved(self):
        # Provider switching must not mutate the canonical role_candidates.
        before = json.dumps(ROUTING_CONFIG["role_candidates"], sort_keys=True)
        select_provider_route(
            PROVIDER_ANYMODEL, task="Ответь коротко",
            routing_config=ROUTING_CONFIG,
            anymodel_catalog=None, anymodel_catalog_error="catalog_missing",
        )
        after = json.dumps(ROUTING_CONFIG["role_candidates"], sort_keys=True)
        self.assertEqual(before, after)


class SecretSafetyTests(unittest.TestCase):
    def test_describe_emits_no_api_key(self):
        rendered = json.dumps(describe_providers(), ensure_ascii=False)
        self.assertNotIn("apiKey", rendered)
        self.assertNotIn("ANYMODEL_API_KEY", rendered)
        self.assertNotIn("Bearer", rendered)


if __name__ == "__main__":
    unittest.main(verbosity=2)