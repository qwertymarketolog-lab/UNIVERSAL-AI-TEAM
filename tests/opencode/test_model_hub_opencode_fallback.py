"""OpenCode free fallback adapter tests; subprocess is always mocked."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from model_hub.opencode_fallback import OpenCodeCLIFallback, OpenCodeFallbackError

MODEL = "opencode/deepseek-v4.1-flash-free"


def event(kind, part):
    return json.dumps({"type": kind, "part": part})


class OpenCodeCLIFallbackTests(unittest.TestCase):
    def make_runner(self, stdout, returncode=0):
        captured = {}
        def runner(command, **kwargs):
            captured["command"] = command
            captured["kwargs"] = kwargs
            return SimpleNamespace(stdout=stdout, returncode=returncode)
        return runner, captured

    def test_runs_pinned_model_and_parses_jsonl(self):
        stdout = "\n".join([
            event("step_start", {"type": "step-start"}),
            event("text", {"type": "text", "text": "Free answer"}),
            event("step_finish", {"type": "step-finish", "tokens": {"input": 12, "output": 4}}),
        ])
        runner, captured = self.make_runner(stdout)
        fallback = OpenCodeCLIFallback(allowed_models=frozenset({MODEL}), runner=runner)
        result = fallback({"messages": [{"role": "user", "content": "hello"}]}, MODEL)
        self.assertEqual(result["choices"][0]["message"]["content"], "Free answer")
        self.assertEqual(result["usage"]["total_tokens"], 16)
        self.assertIn("--model", captured["command"])
        self.assertIn(MODEL, captured["command"])
        self.assertIn("--agent", captured["command"])
        self.assertIn("uat-budget-free-fallback", captured["command"])
        self.assertNotIn("--auto", captured["command"])

    def test_rejects_non_allowlisted_model(self):
        runner, _ = self.make_runner("")
        fallback = OpenCodeCLIFallback(allowed_models=frozenset({MODEL}), runner=runner)
        with self.assertRaises(OpenCodeFallbackError):
            fallback({"messages": [{"role": "user", "content": "hello"}]}, "beget/paid")

    def test_rejects_tool_use_event(self):
        runner, _ = self.make_runner(event("tool_use", {"tool": "bash", "state": {"status": "completed"}}))
        fallback = OpenCodeCLIFallback(allowed_models=frozenset({MODEL}), runner=runner)
        with self.assertRaises(OpenCodeFallbackError):
            fallback({"messages": [{"role": "user", "content": "run shell"}]}, MODEL)

    def test_rejects_tool_messages(self):
        runner, _ = self.make_runner("")
        fallback = OpenCodeCLIFallback(allowed_models=frozenset({MODEL}), runner=runner)
        with self.assertRaises(OpenCodeFallbackError):
            fallback({"messages": [{"role": "function", "content": "x"}]}, MODEL)

    def test_nonzero_cli_exit_fails_closed(self):
        runner, _ = self.make_runner("", returncode=1)
        fallback = OpenCodeCLIFallback(allowed_models=frozenset({MODEL}), runner=runner)
        with self.assertRaises(OpenCodeFallbackError):
            fallback({"messages": [{"role": "user", "content": "hello"}]}, MODEL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
