"""Sleepytoken bridge tests: single execution path through the Dispatcher.

Offline/deterministic. Verifies the bridge never calls providers directly and
that plan/discount/paid/errors all route through the existing Dispatcher +
SleepytokenAdapter.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))

from sleepytoken_adapter import (  # noqa: E402
    PROVIDER_BEGET,
    PROVIDER_OPENCODE,
    QUOTA_AVAILABLE,
    QuotaRecord,
    ValidationError,
)
from sleepytoken_bridge import (  # noqa: E402
    DEFAULT_PROVIDER,
    build_arg_parser,
    run,
)


class FakeDispatcher:
    """Test double exposing both plan() and dispatch()."""

    def __init__(self, *, plan=None, result=None):
        self._plan = plan or {"status": "READY", "roles": []}
        self._result = result or {"status": "COMPLETED", "sessions": []}
        self.plan_calls = []
        self.dispatch_calls = []

    def plan(self, task_id, prompt, directory, allowed_directories, **kwargs):
        self.plan_calls.append({
            "task_id": task_id,
            "prompt": prompt,
            "directory": directory,
            "allowed_directories": allowed_directories,
        })
        return dict(self._plan)

    def dispatch(self, task_id, prompt, directory, allowed_directories, **kwargs):
        self.dispatch_calls.append({
            "task_id": task_id,
            "prompt": prompt,
            "directory": directory,
            "allowed_directories": allowed_directories,
        })
        return dict(self._result)


def _tmp_db():
    return str(Path(tempfile.mkdtemp()) / "tasks.db")


class BridgeArgTests(unittest.TestCase):
    def test_default_provider_is_opencode(self):
        self.assertEqual(DEFAULT_PROVIDER, "UAT-OPENCODE")

    def test_parser_defaults_and_flags(self):
        args = build_arg_parser().parse_args(["hello", "--yes", "--plan-only"])
        self.assertEqual(args.prompt, "hello")
        self.assertTrue(args.yes)
        self.assertTrue(args.plan_only)
        self.assertFalse(args.authorize_paid)

    def test_parser_provider_and_authorize_paid(self):
        args = build_arg_parser().parse_args(
            ["hello", "--provider", "UAT-BEGET", "--authorize-paid"]
        )
        self.assertEqual(args.provider, "UAT-BEGET")
        self.assertTrue(args.authorize_paid)


class BridgeRunTests(unittest.TestCase):
    def test_plan_only_does_not_dispatch(self):
        fake = FakeDispatcher()
        res = run(fake, prompt="digest repo", project_dir=ROOT, plan_only=True)
        self.assertEqual(res["mode"], "plan_only")
        self.assertEqual(len(fake.plan_calls), 1)
        self.assertEqual(fake.dispatch_calls, [])

    def test_dispatch_routes_through_dispatcher_only(self):
        fake = FakeDispatcher()
        res = run(
            fake,
            prompt="digest repo",
            project_dir=ROOT,
            task_db=_tmp_db(),
            provider=PROVIDER_OPENCODE,
            quota={PROVIDER_OPENCODE: QuotaRecord(QUOTA_AVAILABLE, "test", 1.0)},
        )
        self.assertEqual(res["mode"], "dispatch")
        self.assertEqual(len(fake.dispatch_calls), 1)
        call = fake.dispatch_calls[0]
        self.assertEqual(call["task_id"][:3], "st-")
        self.assertEqual(call["prompt"], "digest repo")
        # Directory resolved to the canonical absolute path
        self.assertTrue(call["directory"].startswith("/"))

    def test_no_quota_blocks_without_dispatch(self):
        fake = FakeDispatcher()
        res = run(fake, prompt="digest", project_dir=ROOT, task_db=_tmp_db(),
                  provider=PROVIDER_OPENCODE)
        self.assertTrue(res["blocked"])
        self.assertIn("quota", res.get("reason", ""))
        self.assertEqual(fake.dispatch_calls, [])

    def test_beget_without_approval_blocks_without_dispatch(self):
        fake = FakeDispatcher()
        res = run(
            fake,
            prompt="paid task",
            project_dir=ROOT,
            task_db=_tmp_db(),
            provider=PROVIDER_BEGET,
            quota={PROVIDER_BEGET: QuotaRecord(QUOTA_AVAILABLE, "test", 1.0)},
            authorize_paid=False,
        )
        self.assertTrue(res["blocked"])
        self.assertIn("paid_requires_approval", res.get("reason", ""))
        self.assertEqual(fake.dispatch_calls, [])

    def test_empty_prompt_validation_error(self):
        fake = FakeDispatcher()
        with self.assertRaises(ValidationError):
            run(fake, prompt="  ", project_dir=ROOT)

    def test_bad_project_dir_validation_error(self):
        fake = FakeDispatcher()
        with self.assertRaises(ValidationError):
            run(fake, prompt="x", project_dir="/no/such/dir")

    def test_forbidden_mutation_blocks_without_dispatch(self):
        fake = FakeDispatcher()
        res = run(
            fake,
            prompt="please git push to main",
            project_dir=ROOT,
            task_db=_tmp_db(),
            provider=PROVIDER_OPENCODE,
            quota={PROVIDER_OPENCODE: QuotaRecord(QUOTA_AVAILABLE, "test", 1.0)},
        )
        self.assertTrue(res["blocked"])
        self.assertEqual(fake.dispatch_calls, [])


if __name__ == "__main__":
    unittest.main()
