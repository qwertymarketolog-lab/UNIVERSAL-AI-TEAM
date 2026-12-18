"""Dual-team switch conformance: UAT-FREE-5 vs UAT-BEGET-6.

Verifies the eight profile-mixing protection guarantees without any network,
OpenCode, provider or shell access:

1. FREE never selects a ``beget`` model.
2. FREE never selects a paid AnyModel model.
3. BEGET never auto-switches to FREE.
4. Auditoor always stays free (Nemotron).
5. Paid tasks require explicit approval.
6. Unknown price/availability/balance denies execution.
7. Five and six levels have independent definitions.
8. Switching a profile does not corrupt the other profile.

All behaviour is pure and delegate to ``team_switch`` + the canonical
``provider_policy`` admission gate.
"""
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

import provider_policy
from team_switch import (
    BEGET_PROFILE,
    DECLARATIVE_STATUS,
    FREE_AUDITOR,
    FREE_PROFILE,
    SwitchError,
    build_switch_route,
    evaluate_role_model,
    levels_for,
    load_dual_profiles,
    load_dual_profiles_file,
    max_level,
    resolve_profile,
    roles_for_level,
    switch_profile,
)

DUAL_PATH = ROOT / "config" / "dual-team-profiles.json"
ROUTING_CONFIG = json.loads(
    (ROOT / "config" / "model-routing.json").read_text(encoding="utf-8")
)
PROFILES = load_dual_profiles_file(DUAL_PATH)


def make_catalog(model_id, input_coeff, output_coeff, *, active=True):
    entry = provider_policy.AnyModelEntry(
        model_id=model_id,
        active=active,
        billing_unit="per_1m_tokens",
        input_coefficient=input_coeff,
        output_coefficient=output_coeff,
    )
    return provider_policy.AnyModelCatalog(
        source_endpoint="https://anymodel.org/v1",
        fetched_at=datetime.now(timezone.utc),
        entries={model_id: entry},
    )


def paid_runtime(model_id, *, active=True, price_known=True, balance=True):
    return {
        model_id: {
            "active": active,
            "price_known": price_known,
            "balance_sufficient": balance,
            "pricing_status": "verified_paid" if price_known else "unknown",
        }
    }


def enabled_beget_profiles():
    profiles = copy.deepcopy(PROFILES)
    profiles[BEGET_PROFILE]["paid_models_enabled"] = True
    return profiles


class ProfileResolutionTests(unittest.TestCase):
    def test_commands_resolve_to_canonical_profiles(self):
        self.assertEqual(resolve_profile("/uat-free"), FREE_PROFILE)
        self.assertEqual(resolve_profile("uat-free"), FREE_PROFILE)
        self.assertEqual(resolve_profile("UAT-FREE-5"), FREE_PROFILE)
        self.assertEqual(resolve_profile("/uat-beget"), BEGET_PROFILE)
        self.assertEqual(resolve_profile("uat-beget"), BEGET_PROFILE)
        self.assertEqual(resolve_profile("uat-beget-6"), BEGET_PROFILE)

    def test_unknown_token_rejected(self):
        for bad in ("uat-other", "beget", "free", None, "", " "):
            with self.assertRaises(SwitchError):
                resolve_profile(bad)

    def test_levels_are_independent(self):
        self.assertEqual(levels_for(PROFILES, FREE_PROFILE), (1, 2, 3, 4, 5))
        self.assertEqual(levels_for(PROFILES, BEGET_PROFILE), (1, 2, 3, 4, 5, 6))
        self.assertEqual(max_level(PROFILES, FREE_PROFILE), 5)
        self.assertEqual(max_level(PROFILES, BEGET_PROFILE), 6)
        self.assertEqual(len(PROFILES[FREE_PROFILE]["levels"]), 5)
        self.assertEqual(len(PROFILES[BEGET_PROFILE]["levels"]), 6)
        self.assertNotEqual(
            PROFILES[FREE_PROFILE]["levels"], PROFILES[BEGET_PROFILE]["levels"]
        )


class FreeCantCallBegetTests(unittest.TestCase):
    def test_free_every_role_rejects_beget(self):
        for role, model in PROFILES[FREE_PROFILE]["role_models"].items():
            decision = evaluate_role_model(
                FREE_PROFILE, role, model, profiles=PROFILES,
                routing_config=ROUTING_CONFIG, runtime=paid_runtime(model),
            )
            with self.subTest(role=role):
                self.assertNotIn("beget/", model)
                self.assertTrue(decision["allowed"] or "beget" not in decision["reason"])

    def test_free_explicit_beget_denied(self):
        decision = evaluate_role_model(
            FREE_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=PROFILES,
            routing_config=ROUTING_CONFIG, runtime=paid_runtime("beget/gpt-6.2-sol"),
            authorize_paid=True,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_beget_forbidden_in_free")

    def test_free_route_never_contains_beget(self):
        route = build_switch_route(
            FREE_PROFILE, "Исправь функцию и добавь тест", profiles=PROFILES,
            routing_config=ROUTING_CONFIG, runtime={},
        )
        for item in route["roles"]:
            self.assertNotIn("beget/", str(item.get("model_id")))
            self.assertIs(item["paid_authorized"], False)
        self.assertIs(route["paid_inference_authorized"], False)
        self.assertIs(route["automatic_paid_fallback"], False)


class FreeCantCallPaidAnyModelTests(unittest.TestCase):
    def test_free_anymodel_without_catalog_denied(self):
        model = "anymodel/am/nemotron-3.5-lightning-30b-a3b"
        decision = evaluate_role_model(
            FREE_PROFILE, "qa", model, profiles=PROFILES,
            routing_config=ROUTING_CONFIG, runtime=None,
        )
        self.assertFalse(decision["allowed"])
        self.assertIn("denied_anymodel", decision["reason"])

    def test_free_paid_anymodel_price_nonzero_denied(self):
        model = "anymodel/am/nemotron-3.5-lightning-30b-a3b"
        catalog = make_catalog("am/nemotron-3.5-lightning-30b-a3b", 0.1, 0.1)
        decision = evaluate_role_model(
            FREE_PROFILE, "qa", model, profiles=PROFILES,
            routing_config=ROUTING_CONFIG, runtime=None,
            anymodel_catalog=catalog,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_anymodel_price_nonzero")


class BegetNoAutoSwitchToFreeTests(unittest.TestCase):
    def test_beget_non_auditor_free_model_denied(self):
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "opencode/deepseek-v4.1-flash-free",
            profiles=PROFILES, routing_config=ROUTING_CONFIG, runtime=None,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_auto_switch_to_free_forbidden")

    def test_beget_route_non_auditor_roles_are_beget(self):
        route = build_switch_route(
            BEGET_PROFILE, "Исправь функцию и добавь тест", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG,
            runtime={
                "beget/gpt-6.2-sol": {"active": True, "price_known": True, "balance_sufficient": True},
                "beget/qwen3-coder-next": {"active": True, "price_known": True, "balance_sufficient": True},
                "beget/glm-5.3": {"active": True, "price_known": True, "balance_sufficient": True},
                FREE_AUDITOR: {"active": True, "price_known": True, "balance_sufficient": True},
            },
            authorize_paid=True,
        )
        for item in route["roles"]:
            if item["role"] == "auditor":
                self.assertNotIn("beget/", str(item["model_id"]))
            else:
                self.assertIn("beget/", str(item["model_id"]))


class PaidProfileDisabledTests(unittest.TestCase):
    def test_beget_paid_is_disabled_until_catalog_and_budget_checks_finish(self):
        self.assertFalse(PROFILES[BEGET_PROFILE]["paid_models_enabled"])
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=PROFILES,
            routing_config=ROUTING_CONFIG,
            runtime=paid_runtime("beget/gpt-6.2-sol"),
            authorize_paid=True,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_paid_models_disabled")


class AuditorAlwaysFreeTests(unittest.TestCase):
    def test_auditor_free_in_both_profiles(self):
        self.assertEqual(PROFILES[FREE_PROFILE]["auditor"], FREE_AUDITOR)
        self.assertEqual(PROFILES[BEGET_PROFILE]["auditor"], FREE_AUDITOR)
        self.assertEqual(PROFILES[FREE_PROFILE]["role_models"]["auditor"], FREE_AUDITOR)
        self.assertEqual(PROFILES[BEGET_PROFILE]["role_models"]["auditor"], FREE_AUDITOR)

    def test_auditor_beget_denied_even_when_authorized(self):
        for profile in (FREE_PROFILE, BEGET_PROFILE):
            decision = evaluate_role_model(
                profile, "auditor", "beget/gpt-6.2-sol", profiles=PROFILES,
                routing_config=ROUTING_CONFIG,
                runtime=paid_runtime("beget/gpt-6.2-sol"),
                authorize_paid=True,
            )
            with self.subTest(profile=profile):
                self.assertFalse(decision["allowed"])
                self.assertEqual(decision["reason"], "denied_auditor_must_be_free")


class PaidRequiresApprovalTests(unittest.TestCase):
    def test_beget_paid_without_approval_denied(self):
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG,
            runtime=paid_runtime("beget/gpt-6.2-sol"),
            authorize_paid=False,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_paid_requires_approval")

    def test_beget_paid_with_approval_and_verified_runtime_allowed(self):
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG,
            runtime=paid_runtime("beget/gpt-6.2-sol"),
            authorize_paid=True,
        )
        self.assertTrue(decision["allowed"])
        self.assertIs(decision["paid"], True)
        self.assertIs(decision["paid_authorized"], True)


class UnknownPriceDeniesTests(unittest.TestCase):
    def test_beget_unknown_price_denied(self):
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG,
            runtime=paid_runtime("beget/gpt-6.2-sol", price_known=False),
            authorize_paid=True,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_price_unknown")

    def test_beget_insufficient_balance_denied(self):
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG,
            runtime=paid_runtime("beget/gpt-6.2-sol", balance=False),
            authorize_paid=True,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_insufficient_balance")

    def test_beget_unknown_runtime_denied(self):
        decision = evaluate_role_model(
            BEGET_PROFILE, "lead", "beget/gpt-6.2-sol", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG, runtime={}, authorize_paid=True,
        )
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "denied_runtime_unknown")


class LevelIndependenceTests(unittest.TestCase):
    def test_free_refuses_critical_level_task(self):
        route = build_switch_route(
            FREE_PROFILE, "Подготовь план production релиза", profiles=PROFILES,
            routing_config=ROUTING_CONFIG, runtime={},
        )
        self.assertEqual(route["status"], "HOLD")
        self.assertEqual(route["level"], 6)
        self.assertEqual(route["escalate_to"], BEGET_PROFILE)
        self.assertEqual(route["roles"], [])

    def test_beget_handles_critical_level_task(self):
        runtime = paid_runtime("beget/gpt-6.2-sol")
        runtime.update(paid_runtime("beget/deepseek-v4-pro-0813"))
        runtime.update(paid_runtime("beget/qwen3-coder-next"))
        runtime.update(paid_runtime("beget/glm-5.3"))
        runtime[FREE_AUDITOR] = {"active": True, "price_known": True, "balance_sufficient": True}
        route = build_switch_route(
            BEGET_PROFILE, "Подготовь план production релиза", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG, runtime=runtime, authorize_paid=True,
        )
        self.assertEqual(route["level"], 6)
        self.assertNotEqual(route["status"], "HOLD")

    def test_mutating_free_levels_does_not_affect_beget(self):
        profiles = load_dual_profiles_file(DUAL_PATH)
        original_beget = copy.deepcopy(profiles[BEGET_PROFILE]["levels"])
        profiles[FREE_PROFILE]["levels"]["5"].append("designer")
        self.assertEqual(profiles[BEGET_PROFILE]["levels"], original_beget)
        self.assertNotIn(
            "designer", profiles[BEGET_PROFILE]["levels"]["5"]
        )


class SwitchIsolationTests(unittest.TestCase):
    def test_switch_returns_independent_result(self):
        result = switch_profile(FREE_PROFILE, BEGET_PROFILE, profiles=PROFILES)
        self.assertEqual(result["status"], "SWITCHED")
        self.assertEqual(result["from"], FREE_PROFILE)
        self.assertEqual(result["to"], BEGET_PROFILE)
        self.assertEqual(result["to_max_level"], 6)
        self.assertIs(result["beget_allowed"], True)
        self.assertIs(result["automatic_paid_fallback"], False)

    def test_switch_does_not_mutate_source_profiles(self):
        before_free = copy.deepcopy(PROFILES[FREE_PROFILE])
        before_beget = copy.deepcopy(PROFILES[BEGET_PROFILE])
        switch_profile(FREE_PROFILE, BEGET_PROFILE, profiles=PROFILES)
        switch_profile(BEGET_PROFILE, FREE_PROFILE, profiles=PROFILES)
        self.assertEqual(PROFILES[FREE_PROFILE], before_free)
        self.assertEqual(PROFILES[BEGET_PROFILE], before_beget)

    def test_free_and_beget_routes_are_distinct(self):
        free_route = build_switch_route(
            FREE_PROFILE, "Исправь функцию и добавь тест", profiles=PROFILES,
            routing_config=ROUTING_CONFIG, runtime={},
        )
        runtime = {
            "beget/gpt-6.2-sol": {"active": True, "price_known": True, "balance_sufficient": True},
            "beget/qwen3-coder-next": {"active": True, "price_known": True, "balance_sufficient": True},
            "beget/glm-5.3": {"active": True, "price_known": True, "balance_sufficient": True},
            FREE_AUDITOR: {"active": True, "price_known": True, "balance_sufficient": True},
        }
        beget_route = build_switch_route(
            BEGET_PROFILE, "Исправь функцию и добавь тест", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG, runtime=runtime, authorize_paid=True,
        )
        self.assertEqual(free_route["profile"], FREE_PROFILE)
        self.assertEqual(beget_route["profile"], BEGET_PROFILE)
        free_models = {a["model_id"] for a in free_route["roles"]}
        beget_models = {a["model_id"] for a in beget_route["roles"]}
        self.assertTrue(all(m and "beget/" not in m for m in free_models))
        self.assertTrue(any(m and "beget/" in m for m in beget_models))


class PolicyDeclarationTests(unittest.TestCase):
    def test_no_paid_fallback_and_declarative_status(self):
        for profile in (FREE_PROFILE, BEGET_PROFILE):
            self.assertIs(PROFILES[profile]["automatic_paid_fallback"], False)
        route = build_switch_route(
            BEGET_PROFILE, "Исправь функцию и добавь тест", profiles=enabled_beget_profiles(),
            routing_config=ROUTING_CONFIG,
            runtime={
                "beget/gpt-6.2-sol": {"active": True, "price_known": True, "balance_sufficient": True},
                "beget/qwen3-coder-next": {"active": True, "price_known": True, "balance_sufficient": True},
                "beget/glm-5.3": {"active": True, "price_known": True, "balance_sufficient": True},
                FREE_AUDITOR: {"active": True, "price_known": True, "balance_sufficient": True},
            },
            authorize_paid=True,
        )
        self.assertEqual(route["budget_and_fallback_enforcement"], DECLARATIVE_STATUS)
        self.assertIs(route["execution_authorized"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)