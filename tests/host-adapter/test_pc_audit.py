from __future__ import annotations
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "host-adapter"))
import pc_audit


class PcAuditSafetyTests(unittest.TestCase):
    def test_scope_is_fixed_to_root(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "fixed to /root"):
                pc_audit.inventory_root(Path(temp))

    def test_sensitive_names_are_excluded(self):
        for name in (".env", "bot-token.txt", "credentials.json", "id_rsa"):
            self.assertTrue(pc_audit._sensitive(name), name)

    def test_unrelated_names_are_not_classified_as_secrets(self):
        for name in ("README.md", "project", "src", "package.json"):
            self.assertFalse(pc_audit._sensitive(name), name)

    def test_traversal_is_bounded(self):
        self.assertEqual(pc_audit.MAX_ENTRIES, 50000)
        self.assertEqual(pc_audit.MAX_DEPTH, 6)


if __name__ == "__main__":
    unittest.main()
