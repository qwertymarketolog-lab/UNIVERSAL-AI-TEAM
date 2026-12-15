import sys
import unittest
from pathlib import Path

# Load the policy module from its implementation directory without requiring
# a package rename or changing the repository's existing import conventions.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "audit-orchestrator"))
from policy import ExecutionPolicy, ExecutionRequest, PolicyDenied, assert_execution_allowed


class ExecutionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = ExecutionPolicy(allowed_free_models=frozenset({"opencode/example-free"}))

    def request(self, **overrides):
        values = {
            "model_id": "opencode/example-free",
            "task_approved": True,
            "pricing_status": "verified_free",
            "pricing_evidence": "owner-reviewed registry snapshot",
        }
        values.update(overrides)
        return ExecutionRequest(**values)

    def test_explicit_approved_free_model_is_allowed(self):
        self.assertIsNone(assert_execution_allowed(self.request(), self.policy))

    def test_unknown_model_is_denied(self):
        with self.assertRaisesRegex(PolicyDenied, "allowlist"):
            assert_execution_allowed(self.request(model_id="provider/unknown"), self.policy)

    def test_unapproved_task_is_denied(self):
        with self.assertRaisesRegex(PolicyDenied, "owner-approved"):
            assert_execution_allowed(self.request(task_approved=False), self.policy)

    def test_unknown_pricing_is_denied(self):
        with self.assertRaisesRegex(PolicyDenied, "not verified"):
            assert_execution_allowed(self.request(pricing_status="unknown"), self.policy)

    def test_missing_pricing_evidence_is_denied(self):
        with self.assertRaisesRegex(PolicyDenied, "pricing evidence"):
            assert_execution_allowed(self.request(pricing_evidence=None), self.policy)

    def test_paid_fallback_is_denied(self):
        with self.assertRaisesRegex(PolicyDenied, "fallback"):
            assert_execution_allowed(self.request(automatic_paid_fallback=True), self.policy)

    def test_paid_inference_is_denied_even_if_flags_are_set(self):
        permissive_flags = ExecutionPolicy(
            allowed_free_models=frozenset({"opencode/example-free"}),
            allow_paid_inference=True,
        )
        with self.assertRaisesRegex(PolicyDenied, "not implemented"):
            assert_execution_allowed(self.request(paid_inference_approved=True), permissive_flags)

    def test_child_task_must_be_approved_independently(self):
        child = self.request(is_child_task=True, task_approved=False)
        with self.assertRaises(PolicyDenied):
            assert_execution_allowed(child, self.policy)

    def test_default_policy_denies_every_model(self):
        with self.assertRaisesRegex(PolicyDenied, "allowlist"):
            assert_execution_allowed(self.request(), ExecutionPolicy())


if __name__ == "__main__":
    unittest.main()
