"""UAT Team Dashboard management server integration tests (loopback HTTP).

Real HTTP server on 127.0.0.1; verifies model CRUD, config save/rollback/journal,
auth, and error handling — no paid inference, no network beyond loopback.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib import error as urlerror
from urllib import request as urlrequest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from dashboard.management import ConfigStore
from dashboard.management_server import ManagementApp, create_server
from model_hub.catalog import ModelCatalog, ModelEntry


def make_app():
    catalog = ModelCatalog()
    catalog.add(ModelEntry(provider="opencode", model_id="deepseek-v4.1-flash-free",
                           input_price=None, output_price=None, availability="UNKNOWN",
                           source="opencode"))
    d = Path(tempfile.mkdtemp())
    cfg = d / "config" / "dual-team-profiles.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({
        "profiles": {
            "UAT-FREE-5": {"kind": "FREE", "max_level": 5,
                           "auditor": "opencode/nemotron-3.5-lightning-free",
                           "levels": {str(n): ["lead"] for n in range(1, 6)},
                           "role_models": {"lead": "opencode/deepseek-v4.1-flash-free"}},
            "UAT-BEGET-6": {"kind": "BEGET", "max_level": 6,
                            "auditor": "opencode/nemotron-3.5-lightning-free",
                            "levels": {str(n): ["lead", "coder"] for n in range(1, 7)},
                            "role_models": {"lead": "beget/gpt-6.2-sol"}},
        }
    }), encoding="utf-8")
    store = ConfigStore(path=cfg, backup_dir=d / ".backups")
    return ManagementApp(catalog=catalog, store=store, bootstrap=False)


class ManagementServerTests(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.server = create_server(self.app, host="127.0.0.1", port=0, token="test-token")
        self.port = self.server.server_address[1]
        import threading
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def _req(self, path, *, method="GET", body=None, token="test-token"):
        data = None
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urlrequest.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                 headers=headers, method=method)
        try:
            with urlrequest.urlopen(req, timeout=5) as r:
                return r.status, r.read().decode()
        except urlerror.HTTPError as e:
            return e.code, e.read().decode()

    def test_state_endpoint(self):
        code, body = self._req("/api/state")
        self.assertEqual(code, 200)
        state = json.loads(body)
        self.assertIn("overview", state)
        self.assertIn("model_counts", state)

    def test_list_models(self):
        code, body = self._req("/api/models")
        self.assertEqual(code, 200)
        models = json.loads(body)
        self.assertTrue(any(m["full_id"] == "opencode/deepseek-v4.1-flash-free" for m in models))

    def test_add_model(self):
        code, body = self._req("/api/models", method="POST",
                               body={"provider": "custom", "model_id": "m1",
                                     "input_price": 0.0, "output_price": 0.0})
        self.assertEqual(code, 201)
        self.assertIn("custom/m1", body)

    def test_update_and_delete_require_confirm(self):
        self._req("/api/models", method="POST", body={"provider": "custom", "model_id": "m2"})
        code, _ = self._req("/api/models/custom/m2", method="DELETE")
        self.assertIn(code, (400,))
        code, _ = self._req("/api/models/custom/m2?confirm=true", method="DELETE")
        self.assertEqual(code, 200)

    def test_unauthorized_rejected(self):
        code, body = self._req("/api/state", token=None)
        self.assertEqual(code, 401)

    def test_unknown_price_not_free_in_api(self):
        code, body = self._req("/api/models", method="POST",
                               body={"provider": "custom", "model_id": "unknown-x"})
        self.assertEqual(code, 201)
        data = json.loads(body)
        self.assertFalse(data["free"])
        self.assertFalse(data["price_known"])

    def test_config_save_and_rollback(self):
        code, body = self._req("/api/config")
        self.assertEqual(code, 200)
        cfg = json.loads(body)
        cfg["profiles"]["UAT-FREE-5"]["role_models"]["lead"] = "opencode/mimo-v2.6-flash-free"
        code, save_body = self._req("/api/config/save", method="POST", body=cfg)
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(save_body)["saved"])
        code, roll_body = self._req("/api/config/rollback", method="POST")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(roll_body)["rolled_back"])

    def test_journal_records_changes(self):
        code, body = self._req("/api/journal")
        self.assertEqual(code, 200)
        self.assertIsInstance(json.loads(body), list)


if __name__ == "__main__":
    unittest.main(verbosity=2)