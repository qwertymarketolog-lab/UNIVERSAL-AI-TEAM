"""Hydra coordinator tests: guard rails over the single Dispatcher.

Offline/deterministic; a fake dispatcher stands in for OpenCodeDispatcher so no
HTTP/API calls occur.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "hydra"))
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from coordinator import HydraCoordinator, HydraLimits  # noqa: E402


class FakeDispatcher:
    def __init__(self, result=None, error=None):
        self._result = result or {"status": "COMPLETED", "sessions": []}
        self._error = error
        self.calls = []

    def dispatch(self, task_id, prompt, directory, allowed_directories, **kw):
        self.calls.append({"task_id": task_id, "prompt": prompt})
        if self._error:
            raise self._error
        return dict(self._result)


class HydraLimitsTests(unittest.TestCase):
    def test_defaults(self):
        limits = HydraLimits()
        self.assertEqual(limits.max_agents, 15)
        self.assertEqual(limits.max_delegation_depth, 2)
        self.assertFalse(limits.allow_paid)

    def test_invalid_max_agents(self):
        with self.assertRaises(ValueError):
            HydraLimits(max_agents=0)
        with self.assertRaises(ValueError):
            HydraLimits(max_agents="x")

    def test_invalid_time_budget(self):
        with self.assertRaises(ValueError):
            HydraLimits(time_budget_seconds=-1)


class HydraCoordinatorTests(unittest.TestCase):
    def test_routes_through_single_dispatcher(self):
        fake = FakeDispatcher()
        coord = HydraCoordinator(fake, limits=HydraLimits(
            time_budget_seconds=60, max_tokens=1000))
        res = coord.run("digest repo", directory=ROOT, allowed_directories=[ROOT])
        self.assertEqual(res["status"], "COMPLETED")
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.calls[0]["prompt"], "digest repo")

    def test_delegation_depth_exceeded_blocks(self):
        fake = FakeDispatcher()
        coord = HydraCoordinator(fake, limits=HydraLimits(max_delegation_depth=1))
        res = coord.run("x", directory=ROOT, depth=2)
        self.assertEqual(res["status"], "BLOCKED")
        self.assertEqual(res["reason"], "delegation_depth_exceeded")
        self.assertEqual(fake.calls, [])

    def test_cancel_blocks(self):
        fake = FakeDispatcher()
        coord = HydraCoordinator(fake, limits=HydraLimits())
        coord.request_cancel()
        res = coord.run("x", directory=ROOT)
        self.assertEqual(res["status"], "BLOCKED")
        self.assertEqual(res["reason"], "cancel_requested")
        self.assertEqual(fake.calls, [])

    def test_dispatch_error_is_captured_safely(self):
        fake = FakeDispatcher(error=RuntimeError("boom with secret"))
        coord = HydraCoordinator(fake, limits=HydraLimits())
        res = coord.run("x", directory=ROOT)
        self.assertEqual(res["status"], "FAILED")
        self.assertEqual(res["error"], "boom with secret")
        self.assertLessEqual(len(res["error"]), 500)

    def test_unknown_status_is_not_completed(self):
        fake = FakeDispatcher(result={"status": "UNKNOWN"})
        coord = HydraCoordinator(fake, limits=HydraLimits())
        res = coord.run("x", directory=ROOT)
        self.assertEqual(res["status"], "HOLD")

    def test_synthesis_no_results_holds(self):
        coord = HydraCoordinator(FakeDispatcher(), limits=HydraLimits())
        res = coord.synthesis("goal", [], directory=ROOT)
        self.assertEqual(res["status"], "HOLD")


if __name__ == "__main__":
    unittest.main()
