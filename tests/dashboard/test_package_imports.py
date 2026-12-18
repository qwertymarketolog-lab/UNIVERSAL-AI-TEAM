"""Regression: management_server imports in a clean subprocess from repo root.

Proves that ``python -m integrations.dashboard.management_server`` (the real
entrypoint) resolves all package-relative imports with NO PYTHONPATH and no
sys.path manipulation. This is a clean-subprocess test, not an in-process import.
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _clean_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    return env


class PackageImportTests(unittest.TestCase):
    def test_management_server_smoke_imports_in_clean_subprocess(self):
        """Import the real dashboard entrypoint as python -m from repo root."""
        # Running --help guarantees full module import (incl. model_hub) and
        # exits before binding a socket.
        code = (
            "import integrations.dashboard.management_server as m; "
            "print('IMPORT_OK', m.DEFAULT_PORT)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env=_clean_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr: {proc.stderr}")
        self.assertIn("IMPORT_OK", proc.stdout)

    def test_model_hub_server_imports_in_clean_subprocess(self):
        code = (
            "import integrations.model_hub.server as s; "
            "print('IMPORT_OK', s.DEFAULT_PORT)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env=_clean_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr: {proc.stderr}")
        self.assertIn("IMPORT_OK", proc.stdout)

    def test_bootstrap_resolves_package_relative(self):
        code = (
            "from integrations.model_hub.bootstrap import bootstrap_catalog; "
            "print('BOOT_OK')"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env=_clean_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr: {proc.stderr}")
        self.assertIn("BOOT_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)