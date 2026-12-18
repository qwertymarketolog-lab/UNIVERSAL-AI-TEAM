"""UAT Model Hub — catalog bootstrap tests.

Verifies that server startup populates the catalog from trusted sources:
- OpenCode free models (declared in config, UNKNOWN availability until verified).
- AnyModel via existing AnyModelCatalogSync (best-effort, non-destructive).
- Beget BEGET-6 declared mappings (UNKNOWN price/availability, never auto-paid).

Covers: non-empty catalog on bootstrap; idempotent re-bootstrap (no duplicates);
UNKNOWN price/quota/availability blocking; missing AnyModel key => no fabricated
models; external-catalog error preserving local entries; FREE-5/BEGET-6 intact;
/v1/models returns seeded records; no auto paid fallback; no second router.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.bootstrap import (
    BootstrapResult,
    bootstrap_catalog,
    _declared_catalog,
    _opencode_free_models,
    _beget_role_models,
)
from model_hub.catalog import AVAILABILITY_ACTIVE
from model_hub.pricing import price_decision
from model_hub.router import HubRouter
from model_hub.quotas import QUOTA_UNKNOWN, QuotaRecord


def anymodel_payload():
    return {
        "source_endpoint": "https://anymodel.org/v1",
        "fetched_at": "2026-12-17T11:55:00Z",
        "models": [
            {"id": "am/nemotron-3.5-lightning-30b-a3b",
             "active": True,
             "billing_unit": "per_1m_tokens",
             "input_coefficient": 0, "output_coefficient": 0},
        ],
    }


class BootstrapTests(unittest.TestCase):
    def test_1_nonempty_catalog_on_bootstrap(self):
        catalog, _, result = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        self.assertIsInstance(result, BootstrapResult)
        self.assertGreater(len(catalog), 0)
        self.assertGreater(result.opencode, 0)

    def test_2_anymodel_mock_catalog_imported(self):
        catalog, _, result = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        self.assertGreaterEqual(result.anymodel, 1)
        self.assertIn("anymodel/am/nemotron-3.5-lightning-30b-a3b", catalog)

    def test_3_rebootstrap_no_duplicates(self):
        _, _, r1 = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        _, _, r2 = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        # OpenCode seed count stable; AnyModel sync idempotent (updated not duplicated).
        self.assertEqual(r1.opencode, r2.opencode)
        self.assertEqual(r2.anymodel, 1)  # one entry, not two

    def test_4_unknown_price_quota_availability_block(self):
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        router = HubRouter(catalog)
        # A seeded OpenCode free model has UNKNOWN availability => HOLD.
        for full_id in catalog.list_full_ids():
            entry = catalog.get(full_id)
            if entry.provider == "opencode":
                route = router.select_manual(full_id)
                # UNKNOWN availability blocks (never auto-paid fallback).
                self.assertEqual(route.status, "HOLD")
                break
        # Unknown price blocks on the free route.
        self.assertFalse(price_decision(None, None, free_route=True)["allowed"])

    def test_5_missing_anymodel_key_no_fabricated_models(self):
        def no_key():
            raise RuntimeError("ANYMODEL_API_KEY not set")
        catalog, _, result = bootstrap_catalog(anymodel_fetch=no_key)
        # The 3 DECLARED AnyModel models are seeded (UNKNOWN/UNVERIFIED), but a
        # missing key must not fabricate any additional AnyModel entries and must
        # not mark them active/free/verified.
        expected = {
            "anymodel/am/nemotron-3.5-lightning-30b-a3b",
            "anymodel/am/nemotron-3-ultra-550b-a55b",
            "anymodel/am/laguna-xs-2.1",
        }
        anymodel_ids = {
            fid for fid in catalog.list_full_ids() if fid.startswith("anymodel/")
        }
        self.assertEqual(anymodel_ids, expected)
        for fid in anymodel_ids:
            entry = catalog.get(fid)
            self.assertEqual(entry.availability, "UNKNOWN")
            self.assertFalse(entry.price_known)
            self.assertEqual(entry.verification_status, "UNVERIFIED")
        self.assertTrue(result.anymodel_sync.get("unavailable", False))

    def test_6_external_catalog_error_does_not_break_local(self):
        _, _, ok = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        self.assertGreater(ok.opencode, 0)
        # Second run with a failing source still yields OpenCode seed intact.
        catalog2, _, r2 = bootstrap_catalog(anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertGreaterEqual(catalog2.__len__(), ok.opencode)

    def test_7_free5_beget6_mappings_unchanged(self):
        dual = json.loads((ROOT / "config" / "dual-team-profiles.json").read_text())
        free = dual["profiles"]["UAT-FREE-5"]
        beget = dual["profiles"]["UAT-BEGET-6"]
        self.assertEqual(free["max_level"], 5)
        self.assertEqual(beget["max_level"], 6)
        self.assertEqual(free["auditor"], "opencode/nemotron-3.5-lightning-free")
        self.assertEqual(beget["auditor"], "opencode/nemotron-3.5-lightning-free")

    def test_8_v1_models_returns_seeded(self):
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        full_ids = set(catalog.list_full_ids())
        self.assertTrue(any(i.startswith("opencode/") for i in full_ids))
        self.assertIn("anymodel/am/nemotron-3.5-lightning-30b-a3b", full_ids)

    def test_9_no_auto_paid_fallback(self):
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        router = HubRouter(catalog, quotas={
            "opencode": QuotaRecord(state="EXHAUSTED", source="s", checked_at=0.0),
        })
        for full_id in catalog.list_full_ids():
            if full_id.startswith("opencode/"):
                route = router.select_manual(full_id)
                self.assertEqual(route.status, "HOLD")
                self.assertIsNone(route.model_id)
                break

    def test_10_single_router_registry_dispatcher(self):
        # bootstrap reuses one catalog + one router; no second router/registry.
        import model_hub.router
        import model_hub.catalog
        import model_hub.registry
        self.assertTrue(hasattr(model_hub.router, "HubRouter"))
        self.assertTrue(hasattr(model_hub.catalog, "ModelCatalog"))
        self.assertTrue(hasattr(model_hub.registry, "HubRegistry"))
        # OpenCodeDispatcher is not re-implemented in model_hub.
        self.assertFalse(hasattr(model_hub, "dispatcher"))


class PriceCorrectionTests(unittest.TestCase):
    def test_opencode_free_suffix_is_not_proof_of_free_price(self):
        # The -free suffix must NOT imply a confirmed zero price: seeded
        # OpenCode models have UNKNOWN price and must be DENY for routing.
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        for full_id in catalog.list_full_ids():
            entry = catalog.get(full_id)
            if entry.provider == "opencode":
                self.assertFalse(entry.price_known)
                self.assertIsNone(entry.input_price)
                self.assertIsNone(entry.output_price)

    def test_confirmed_zero_price_free_only_from_trusted_source(self):
        # A trusted source supplying explicit zero price => FREE. The seeds
        # alone (no source) stay UNKNOWN. This is enforced by the ModelEntry
        # semantics: price_known requires explicit numbers, availability ACTIVE.
        from model_hub.catalog import AVAILABILITY_ACTIVE, VERIFICATION_VERIFIED, ModelEntry
        confirmed = ModelEntry(
            provider="opencode", model_id="confirmed-free",
            input_price=0.0, output_price=0.0,
            availability=AVAILABILITY_ACTIVE,
            verification_status=VERIFICATION_VERIFIED,
            quota_status="AVAILABLE", source="trusted")
        self.assertTrue(confirmed.is_free)
        self.assertTrue(confirmed.price_known)
        # Unseeded/unknown-price same model name would NOT be free.
        unconfirmed = ModelEntry(
            provider="opencode", model_id="unconfirmed-free",
            input_price=None, output_price=None, source="seed")
        self.assertFalse(unconfirmed.is_free)

    def test_unknown_price_blocks_router(self):
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        router = HubRouter(catalog)
        for full_id in catalog.list_full_ids():
            if full_id.startswith("opencode/"):
                route = router.select_manual(full_id)
                # Either UNKNOWN availability or UNKNOWN price => HOLD (DENY).
                self.assertEqual(route.status, "HOLD")
                break


class PersistenceTests(unittest.TestCase):
    def test_restart_preserves_anymodel_with_unavailable_source(self):
        import tempfile
        from model_hub.bootstrap import save_catalog, load_catalog
        store = Path(tempfile.mkdtemp()) / "catalog.json"

        # First run: import AnyModel and persist.
        catalog1, _, r1 = bootstrap_catalog(
            anymodel_fetch=lambda: anymodel_payload(), persist_path=store)
        self.assertIn("anymodel/am/nemotron-3.5-lightning-30b-a3b", catalog1)

        # Second run: AnyModel source unavailable; restored catalog must retain it.
        def down():
            raise RuntimeError("anymodel down")
        catalog2, _, r2 = bootstrap_catalog(anymodel_fetch=down, persist_path=store)
        self.assertIn("anymodel/am/nemotron-3.5-lightning-30b-a3b", catalog2)
        self.assertGreaterEqual(r2.restored, 1)

    def test_corrupt_store_does_not_grant_unknown_execution(self):
        import tempfile
        from model_hub.bootstrap import load_catalog
        store = Path(tempfile.mkdtemp()) / "corrupt.json"
        store.write_text("{ not valid json", encoding="utf-8")
        self.assertIsNone(load_catalog(store))
        store.write_text('{"models": "not-a-list"}', encoding="utf-8")
        self.assertIsNone(load_catalog(store))

    def test_atomic_save_roundtrip(self):
        import tempfile
        from model_hub.bootstrap import save_catalog, load_catalog
        store = Path(tempfile.mkdtemp()) / "cat.json"
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload(), persist_path=store)
        reloaded = load_catalog(store)
        self.assertIsNotNone(reloaded)
        self.assertEqual(set(reloaded.list_full_ids()), set(catalog.list_full_ids()))

    def test_metadata_roundtrip_through_persistence(self):
        import tempfile
        from model_hub.bootstrap import bootstrap_catalog, load_catalog
        from model_hub.registry import HubRegistry, RegistryRecord

        store = Path(tempfile.mkdtemp()) / "meta.json"
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload(), persist_path=store)
        # Inject rich metadata via registry and re-save.
        reg = HubRegistry(catalog)
        reg.register_model(RegistryRecord(
            provider="anymodel", model_id="am/rich-model",
            input_price=0.0, output_price=0.0,
            billing_unit="per_1m_tokens",
            name="Rich Model", description="desc",
            capabilities=frozenset({"text", "reranking"}),
            context_length=12345,
            availability="ACTIVE",
            source="anymodel"))
        from model_hub.bootstrap import save_catalog
        save_catalog(catalog, store)
        reloaded = load_catalog(store)
        entry = reloaded.get("anymodel/am/rich-model")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.billing_unit, "per_1m_tokens")
        self.assertEqual(entry.name, "Rich Model")
        self.assertEqual(entry.description, "desc")
        self.assertEqual(entry.context_length, 12345)
        self.assertIn("reranking", entry.capabilities)

    def test_persisted_store_never_contains_secrets(self):
        import tempfile
        import json
        from model_hub.bootstrap import bootstrap_catalog, save_catalog

        store = Path(tempfile.mkdtemp()) / "sec.json"
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload(), persist_path=store)
        raw = json.loads(store.read_text(encoding="utf-8"))
        rendered = json.dumps(raw)
        self.assertNotIn("api_key", rendered.casefold())
        self.assertNotIn("authorization", rendered.casefold())
        self.assertNotIn("bearer", rendered.casefold())


class BegetSeedTests(unittest.TestCase):
    def test_beget_models_seeded_unknown_price(self):
        from model_hub.bootstrap import _beget_role_models
        ids = _beget_role_models()
        self.assertGreater(len(ids), 0)
        catalog, _, _ = bootstrap_catalog(anymodel_fetch=lambda: anymodel_payload())
        for fid in catalog.list_full_ids():
            if fid.startswith("beget/"):
                entry = catalog.get(fid)
                # Beget must never be treated free; price unknown or paid.
                self.assertNotEqual(entry.is_free, True)
                self.assertEqual(entry.availability, "UNKNOWN")


class RosterTests(unittest.TestCase):
    """Canonical declared-roster coverage (TASK-007 reconciliation)."""

    def test_1_declared_roster_is_46_models(self):
        roster = _declared_catalog()
        self.assertEqual(len(roster), 46)
        self.assertEqual(sum(1 for f in roster if f.startswith("opencode/")), 11)
        self.assertEqual(sum(1 for f in roster if f.startswith("beget/")), 32)
        self.assertEqual(sum(1 for f in roster if f.startswith("anymodel/")), 3)

    def test_2_bootstrap_seeds_all_46(self):
        catalog, _, result = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down"))
        )
        self.assertEqual(len(catalog), 46)
        self.assertEqual(result.opencode, 11)
        self.assertEqual(result.beget, 32)
        self.assertEqual(
            len([f for f in catalog.list_full_ids() if f.startswith("anymodel/")]), 3
        )

    def test_3_roster_entries_are_non_executable_declarations(self):
        catalog, _, _ = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down"))
        )
        for fid in catalog.list_full_ids():
            if fid.startswith("anymodel/"):
                continue  # these may be enriched by sync; checked elsewhere
            entry = catalog.get(fid)
            self.assertFalse(entry.price_known)
            self.assertEqual(entry.availability, "UNKNOWN")
            self.assertEqual(entry.verification_status, "UNVERIFIED")

    def test_4_roster_has_no_duplicate_canonical_ids(self):
        catalog, _, _ = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down"))
        )
        ids = catalog.list_full_ids()
        self.assertEqual(len(ids), len(set(ids)))


class RestoreMergeTests(unittest.TestCase):
    """Restore + merge must never delete persisted entries or user data."""

    def test_1_restored_catalog_merges_with_roster_no_delete(self):
        import tempfile
        from model_hub.bootstrap import save_catalog, load_catalog
        from model_hub.catalog import ModelEntry

        store = Path(tempfile.mkdtemp()) / "catalog.json"
        # Pre-seed a persisted catalog with a small subset plus one user entry.
        base, _, _ = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down"))
        )
        user = ModelEntry(provider="user", model_id="custom-model", source="dashboard")
        base.add(user)
        save_catalog(base, store)

        # Re-bootstrap from the store with AnyModel unavailable.
        catalog, _, result = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down")),
            persist_path=store,
        )
        self.assertEqual(len(catalog), 47)  # 46 roster + 1 user entry
        self.assertEqual(result.restored, 47)  # loaded persisted snapshot
        self.assertIn("user/custom-model", catalog)
        self.assertIn("opencode/big-pickle", catalog)  # roster filled in

    def test_2_existing_verified_data_not_overwritten_by_seed(self):
        import tempfile
        from model_hub.bootstrap import save_catalog
        from model_hub.catalog import AVAILABILITY_ACTIVE, VERIFICATION_VERIFIED, ModelEntry

        store = Path(tempfile.mkdtemp()) / "catalog.json"
        catalog, _, _ = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down"))
        )
        # Mark a model as verified-active (simulating a previously confirmed record).
        entry = catalog.get("opencode/nemotron-3.5-lightning-free")
        verified = ModelEntry(
            provider=entry.provider, model_id=entry.model_id,
            input_price=0.0, output_price=0.0,
            availability=AVAILABILITY_ACTIVE,
            verification_status=VERIFICATION_VERIFIED,
            quota_status="AVAILABLE", source="trusted",
        )
        catalog.add(verified)
        save_catalog(catalog, store)

        reloaded, _, _ = bootstrap_catalog(
            anymodel_fetch=lambda: (_ for _ in ()).throw(RuntimeError("down")),
            persist_path=store,
        )
        kept = reloaded.get("opencode/nemotron-3.5-lightning-free")
        # The seed must not downgrade the previously verified record.
        self.assertEqual(kept.verification_status, VERIFICATION_VERIFIED)
        self.assertEqual(kept.availability, AVAILABILITY_ACTIVE)
        self.assertTrue(kept.is_free)


if __name__ == "__main__":
    unittest.main(verbosity=2)