import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from integrations.discovery.read_only import APP_EXECUTABLES, ReadOnlyDiscoveryAdapter, _json_endpoint_candidates, _safe_endpoint


class ReadOnlyDiscoveryTests(unittest.TestCase):
    def test_endpoint_redacts_credentials_query_and_fragment(self):
        self.assertEqual(_safe_endpoint("https://user:secret@example.com:8443/v1?token=abc#x"), "https://example.com:8443/v1")

    def test_rejects_non_http_endpoint(self):
        self.assertIsNone(_safe_endpoint("file:///tmp/model"))
        self.assertIsNone(_safe_endpoint("not-a-url"))

    def test_extracts_only_provider_base_urls(self):
        payload = {"provider": {"private": {"options": {"baseURL": "https://api.example/v1", "apiKey": "DO_NOT_COPY"}}}}
        self.assertEqual(_json_endpoint_candidates(payload), [("private", "https://api.example/v1")])
        self.assertNotIn("DO_NOT_COPY", repr(_json_endpoint_candidates(payload)))

    def test_discovers_path_apps_without_running_them(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "opencode"
            binary.write_text("placeholder")
            binary.chmod(0o755)
            adapter = ReadOnlyDiscoveryAdapter(home=temp, path=temp)
            with patch("integrations.discovery.read_only._probe_loopback", return_value="unknown"):
                found = adapter.detect({})
            opencode = next(item for item in found if item.display_name == "Opencode")
            self.assertEqual(opencode.install_state, "installed")
            self.assertTrue(any(item.install_state == "not_found" for item in found))

    def test_reads_allowlisted_json_config_and_records_endpoint_without_secret(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / ".config/opencode/opencode.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"provider": {"remote": {"options": {"baseURL": "https://api.example/v1", "apiKey": "secret"}}}}))
            adapter = ReadOnlyDiscoveryAdapter(home=temp, path="")
            with patch("integrations.discovery.read_only._probe_loopback", return_value="unknown"):
                found = adapter.detect({})
            endpoint_records = [item for item in found if item.type == "endpoint"]
            self.assertEqual(len(endpoint_records), 1)
            self.assertEqual(endpoint_records[0].endpoint, "https://api.example/v1")
            self.assertNotIn("secret", repr(endpoint_records[0].to_dict()))
            self.assertEqual(endpoint_records[0].origin, "remote")

    def test_never_connects_or_starts(self):
        adapter = ReadOnlyDiscoveryAdapter()
        self.assertEqual(adapter.connect("x", {}).status, "unsupported")
        self.assertEqual(adapter.start("x").status, "unsupported")
        self.assertEqual(adapter.stop("x").status, "unsupported")

    def test_non_loopback_endpoint_is_not_probed(self):
        from integrations.discovery.read_only import _probe_loopback
        self.assertEqual(_probe_loopback("https://api.example/v1"), "unknown")


    def test_known_applications_absent_from_path_are_not_found_not_uninstalled(self):
        with tempfile.TemporaryDirectory() as temp:
            adapter = ReadOnlyDiscoveryAdapter(home=temp, path="")
            with patch("integrations.discovery.read_only._probe_loopback", return_value="unknown"):
                found = adapter.detect({})
            app_records = [item for item in found if item.type == "application"]
            self.assertEqual(len(app_records), len(APP_EXECUTABLES))
            self.assertTrue(all(item.install_state == "not_found" for item in app_records))
            self.assertTrue(all("discovery.read" in item.capabilities for item in app_records))

    def test_previously_found_application_transitions_to_not_found(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "opencode"
            binary.write_text("placeholder")
            binary.chmod(0o755)
            adapter = ReadOnlyDiscoveryAdapter(home=temp, path=temp)
            with patch("integrations.discovery.read_only._probe_loopback", return_value="unknown"):
                first = adapter.detect({})
            first_opencode = next(item for item in first if item.display_name == "Opencode")
            self.assertEqual(first_opencode.install_state, "installed")

            adapter.path = ""
            with patch("integrations.discovery.read_only._probe_loopback", return_value="unknown"):
                second = adapter.detect({})
            second_opencode = next(item for item in second if item.display_name == "Opencode")
            self.assertEqual(second_opencode.id, first_opencode.id)
            self.assertEqual(second_opencode.install_state, "not_found")

if __name__ == "__main__":
    unittest.main()
