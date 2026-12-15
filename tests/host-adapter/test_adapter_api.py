from __future__ import annotations
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "host-adapter"))
import adapter

class AdapterOpenCodeApiTests(unittest.TestCase):
    def test_create_session_sends_only_supported_session_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            project=SimpleNamespace(root=root)
            with patch.object(adapter,"resolve_project",return_value=project), \
                 patch.object(adapter,"oc",return_value={"id":"ses_1234567890"}) as call, \
                 patch.object(adapter,"SESSIONS_DIR",root/"sessions"):
                record=adapter.create_session("alpha","test")
            args,kwargs=call.call_args
            self.assertEqual(args[0],"POST")
            self.assertIn("/session?",args[1])
            self.assertEqual(args[2],{"title":"STAGING test"})
            self.assertNotIn("agent",args[2])
            self.assertNotIn("permission",args[2])
            self.assertEqual(record["id"],"ses_1234567890")

if __name__ == "__main__":
    unittest.main()
