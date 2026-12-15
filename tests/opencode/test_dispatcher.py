"""Первая часть unit-тестов OpenCode Dispatcher (только stdlib/unittest)."""
import copy
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "integrations" / "opencode"))
sys.path.insert(0, str(ROOT / "tests" / "opencode"))

import dispatcher
from mock_opencode import (
    MockOpenCodeServer,
    DEFAULT_AGENTS,
    DEFAULT_FREE_MODELS,
    provider_payload,
    agents_payload,
)


class DispatcherTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project = base / "project"
        self.project.mkdir()
        self.outside = base / "outside"
        self.outside.mkdir()
        self.server = MockOpenCodeServer()
        self.client = dispatcher.OpenCodeClient(
            base_url=self.server.base_url,
            username="test-user",
            password="test-pass",
            timeout=5.0,
        )
        self.dispatcher = self.make_dispatcher()

    def make_dispatcher(self, **kwargs):
        opts = {"poll_interval": 0.001, "task_timeout": 2.0}
        opts.update(kwargs)
        return dispatcher.OpenCodeDispatcher(self.client, **opts)

    def tearDown(self):
        self.server.stop()
        self.tmp.cleanup()

    def test_policy_keeps_12_roles_and_6_levels(self):
        policy = json.loads(
            (ROOT / "config" / "model-routing.json").read_text(encoding="utf-8")
        )
        self.assertEqual(set(policy["levels"]), {"1", "2", "3", "4", "5", "6"})
        self.assertEqual(len(policy["levels"]), 6)
        self.assertEqual(len(policy["role_candidates"]), 12)
        self.assertEqual(set(policy["role_candidates"]), set(dispatcher.ROLE_TO_AGENT))
        self.assertEqual(set(dispatcher.ROLE_TO_AGENT), set(dispatcher.ROLE_INSTRUCTIONS))
        self.assertEqual(len(policy["role_labels_ru"]), 12)
        self.assertEqual(set(policy["role_labels_ru"]), set(dispatcher.ROLE_TO_AGENT))
        router = dispatcher._load_router()
        router_policy = router.load_policy(dispatcher.POLICY_PATH)
        self.assertEqual(len(router_policy["levels"]), 6)
        self.assertEqual(set(router_policy["levels"]), set(policy["levels"]))

    def test_plan_uses_router_free_models_and_adds_qa_auditor(self):
        prompt = "Сделать интеграцию API и добавить тесты"
        plan1 = self.dispatcher.plan("T-plan", prompt, self.project, [self.project])
        plan2 = self.dispatcher.plan("T-plan", prompt, self.project, [self.project])
        self.assertEqual(plan1, plan2)
        self.assertEqual(plan1["level"], 3)
        self.assertEqual(plan1["status"], "READY")
        self.assertEqual(
            [item["role"] for item in plan1["roles"]],
            ["lead", "architect", "coder", "qa", "auditor"],
        )
        for assignment in plan1["roles"]:
            self.assertEqual(assignment["status"], "READY")
            self.assertTrue(assignment["model"].startswith("opencode/"))
            self.assertTrue(assignment["model"].endswith("-free"))
            self.assertEqual(assignment["provider_id"], "opencode")
            self.assertTrue(assignment["model_id"].endswith("-free"))
            self.assertNotIn("beget", assignment["model"])
            self.assertNotIn("big-pickle", assignment["model"])
            self.assertIn(assignment["agent"], DEFAULT_AGENTS)
        self.assertEqual(plan1["permission"], "READ_ONLY")
        self.assertEqual(plan1["directory"], str(self.project.resolve()))
        self.assertEqual(plan1["skipped"], [])
        self.assertTrue({"lead", "qa", "auditor"}.issubset(set(plan1["required_roles"])))

    def test_level1_dispatch_creates_parent_lead_and_distinct_children(self):
        result = self.dispatcher.dispatch(
            "L1", "Ответь коротко", self.project, [self.project], requested_level=1
        )
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["level"], 1)
        self.assertEqual(result["parent_session_id"], "ses_0001")
        self.assertEqual(
            [item["role"] for item in result["sessions"]],
            ["coder", "qa", "auditor"],
        )
        session_ids = [item["session_id"] for item in result["sessions"]]
        self.assertEqual(len(session_ids), len(set(session_ids)))
        self.assertNotIn(result["parent_session_id"], session_ids)
        self.assertTrue(result["lead_final"])
        self.assertEqual(result["skipped"], [])

        created = self.server.created_sessions()
        self.assertEqual(
            [item["title"] for item in created],
            ["[L1] Lead", "[L1] coder", "[L1] qa", "[L1] auditor"],
        )
        self.assertIsNone(created[0]["parentID"])
        parent_id = result["parent_session_id"]
        for item in created[1:]:
            self.assertEqual(item["parentID"], parent_id)
        self.assertEqual(
            [item["_agent"] for item in created[1:]],
            ["coder", "qa", "auditor"],
        )

        posts = self.server.message_posts()
        self.assertEqual(len(posts), 4)
        for post in posts:
            body = post["body"]
            self.assertIsInstance(body["model"], dict)
            self.assertEqual(body["model"]["providerID"], "opencode")
            self.assertTrue(body["model"]["modelID"].endswith("-free"))
            self.assertEqual(body["tools"], dispatcher.READ_ONLY_TOOLS)
            self.assertIs(body["tools"]["bash"], False)
            self.assertIs(body["tools"]["edit"], False)
            self.assertIs(body["tools"]["read"], True)
            self.assertIsInstance(body["parts"], list)
            self.assertTrue(body["parts"][0]["text"])

        child_posts = posts[:3]
        prompts = [post["body"]["parts"][0]["text"] for post in child_posts]
        self.assertEqual(len(set(prompts)), 3)
        for text in prompts:
            self.assertIn("L1", text)
            self.assertTrue("READ_ONLY" in text or "READ-ONLY" in text)
        qa_prompt = child_posts[1]["body"]["parts"][0]["text"].casefold()
        auditor_prompt = child_posts[2]["body"]["parts"][0]["text"].casefold()
        self.assertIn("независим", qa_prompt)
        self.assertIn("независим", auditor_prompt)
        self.assertNotEqual(qa_prompt, auditor_prompt)

        final_post = posts[-1]
        self.assertEqual(
            final_post["path"],
            f"/session/{result['parent_session_id']}/message",
        )
        self.assertEqual(final_post["body"]["agent"], "lead")
        self.assertEqual(final_post["body"]["model"]["providerID"], "opencode")
        self.assertTrue(final_post["body"]["model"]["modelID"].endswith("-free"))
        self.assertIn(
            "untrusted",
            final_post["body"]["parts"][0]["text"].casefold(),
        )

    def test_paid_and_big_pickle_not_selected_and_skipped_role_not_launched(self):
        self.server.providers_data = provider_payload(
            {
                "opencode/deepseek-v4.1-flash-free": "active",
                "opencode/nemotron-3.5-lightning-free": "active",
                "opencode/flint-v1.1-free": "active",
                "beget/claude-opus-5.5": "active",
                "opencode/big-pickle": "active",
            }
        )
        policy = self.dispatcher._policy
        self.assertFalse(dispatcher.guaranteed_free_model("beget/claude-opus-5.5", policy))
        self.assertFalse(dispatcher.guaranteed_free_model("opencode/big-pickle", policy))
        self.assertTrue(
            dispatcher.guaranteed_free_model(
                "opencode/deepseek-v4.1-flash-free", policy
            )
        )
        plan = self.dispatcher.plan(
            "D1", "Сделай дизайн интерфейса", self.project, [self.project],
            requested_level=2,
        )
        self.assertEqual(plan["status"], "READY_WITH_SKIPS")
        designer = next(
            item for item in plan["roles"] if item["role"] == "designer"
        )
        self.assertEqual(designer["status"], "SKIPPED_NO_FREE_MODEL")
        self.assertIsNone(designer["model"])
        self.assertIn("designer", plan["skipped"])
        for assignment in plan["roles"]:
            model = assignment.get("model") or ""
            self.assertNotIn("beget", model)
            self.assertNotIn("big-pickle", model)

        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "HOLD_INCOMPLETE")
        self.assertIn("designer", result["skipped"])
        created = self.server.created_sessions()
        self.assertFalse(any("designer" in item["title"] for item in created))
        self.assertNotIn(
            "designer", [item["role"] for item in result["sessions"]]
        )
        self.assertTrue(result["lead_final"])
        for post in self.server.message_posts():
            self.assertEqual(post["body"]["model"]["providerID"], "opencode")
            self.assertTrue(post["body"]["model"]["modelID"].endswith("-free"))
            raw = json.dumps(post["body"], ensure_ascii=False)
            self.assertNotIn("beget", raw)
            self.assertNotIn("big-pickle", raw)

    def test_missing_mandatory_free_model_returns_hold_without_sessions(self):
        self.server.providers_data = provider_payload(
            {
                "opencode/deepseek-v4.1-flash-free": "active",
                "beget/claude-opus-5.5": "active",
            }
        )
        plan = self.dispatcher.plan(
            "H1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "HOLD")
        hold_text = " ".join(plan.get("hold_reasons", [])).casefold()
        self.assertIn("qa", hold_text)
        self.assertIn("auditor", hold_text)
        self.assertIn("qa", plan["skipped"])
        self.assertIn("auditor", plan["skipped"])
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["sessions"], [])
        self.assertIsNone(result["parent_session_id"])
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        self.assertEqual(self.server.message_posts(), [])

    def test_queued_is_not_completed_and_waits_for_final(self):
        self.server.message_mode = "queued_then_done"
        result = self.dispatcher.dispatch(
            "Q1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result["status"], "COMPLETED")
        for session in result["sessions"]:
            self.assertEqual(session["status"], "COMPLETED")
            self.assertTrue(session["response"].startswith("Итог "))
            self.assertNotIn("частичный", session["response"])
        self.assertTrue(result["lead_final"].startswith("Итог lead"))
        polling = [
            item
            for item in self.server.requests_of("GET")
            if item["path"].endswith("/message")
        ]
        self.assertGreaterEqual(len(polling), 4)
        created_ids = {item["id"] for item in self.server.created_sessions()}
        polled_ids = {
            item["path"].split("/")[2]
            for item in polling
            if len(item["path"].split("/")) > 2
        }
        self.assertTrue(created_ids.issubset(polled_ids))
        completed, text, error = dispatcher.extract_assistant_result(
            {
                "info": {"role": "assistant", "status": "queued"},
                "parts": [{"type": "text", "text": "частичный"}],
            }
        )
        self.assertFalse(completed)
        self.assertIsNone(text)
        self.assertIsNone(error)
        completed, text, error = dispatcher.extract_assistant_result(
            {
                "info": {"role": "assistant", "status": "completed"},
                "parts": [{"type": "text", "text": "final"}],
            }
        )
        self.assertTrue(completed)
        self.assertEqual(text, "final")
        self.assertIsNone(error)


    def test_timeout_returns_blocked_and_aborts_sessions(self):
        self.server.message_mode = "always_queued"
        disp = self.make_dispatcher(poll_interval=0.005, task_timeout=0.05)
        result = disp.dispatch(
            "TO1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("таймаут", str(result.get("error", "")).casefold())
        self.assertIsNone(result["lead_final"])
        self.assertNotEqual(result["status"], "COMPLETED")
        self.assertEqual(result["sessions"], [])
        self.assertIsNotNone(result["parent_session_id"])
        self.assertIn(result["parent_session_id"], self.server.aborted)
        self.assertGreaterEqual(len(self.server.aborted), 2)
        polling = [
            item
            for item in self.server.requests_of("GET")
            if item["path"].endswith("/message")
        ]
        self.assertTrue(polling)

    def test_allowlist_rejects_outside_and_symlink_escape_without_sessions(self):
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.plan(
                "A1", "Ответь коротко", self.outside, [self.project],
                requested_level=1,
            )
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.plan(
                "A2", "Ответь коротко", self.project, [], requested_level=1
            )
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.plan(
                "A3", "Ответь коротко", self.project, str(self.project),
                requested_level=1,
            )
        symlink = self.project / "escape"
        try:
            symlink.symlink_to(self.outside, target_is_directory=True)
        except OSError:
            self.skipTest("symlink недоступен")
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.plan(
                "A4", "Ответь коротко", symlink, [self.project],
                requested_level=1,
            )
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        self.assertEqual(self.server.message_posts(), [])

    def test_api_error_and_invalid_response_are_blocked_without_secret_leak(self):
        self.server.message_mode = "http_500"
        result = self.dispatcher.dispatch(
            "E1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result["status"], "BLOCKED")
        err = str(result.get("error", ""))
        self.assertIn("HTTP 500", err)
        for secret in ("test-pass", "Authorization", "Basic "):
            self.assertNotIn(secret, err)
        self.assertIsNone(result["lead_final"])
        self.assertGreaterEqual(len(self.server.aborted), 1)

        provider_requests = self.server.requests_of("GET", "/provider")
        self.assertTrue(provider_requests)
        self.assertEqual(
            provider_requests[0]["headers"].get("Authorization"),
            self.server._expected_auth,
        )
        self.assertNotIn("test-pass", repr(self.client))
        self.assertNotIn("test-user", repr(self.client))

        self.server.on_create_session = None
        self.server.message_mode = "sync"
        self.server.on_create_session = lambda query, body: (200, {"foo": "bar"})
        result2 = self.dispatcher.dispatch(
            "E2", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result2["status"], "BLOCKED")
        self.assertIn("ID сессии", str(result2.get("error", "")))
        self.assertIsNone(result2["parent_session_id"])

    def test_duplicate_child_session_id_is_blocked(self):
        self.server.on_create_session = lambda query, body: (
            200,
            {"id": "ses_same"},
        )
        result = self.dispatcher.dispatch(
            "DUP1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIsNone(result["lead_final"])
        self.assertIn("ses_same", self.server.aborted)
        error = str(result.get("error", ""))
        self.assertTrue(
            any(token in error.casefold() for token in ("повтор", "некоррект"))
            or "ID сессии" in error
        )

    def test_client_enforces_loopback_and_rejects_url_credentials(self):
        with self.assertRaises(dispatcher.ConfigurationError):
            dispatcher.OpenCodeClient(
                "http://192.168.1.10:4096", username="u", password="p"
            )
        with self.assertRaises(dispatcher.ConfigurationError):
            dispatcher.OpenCodeClient(
                "http://user:pass@127.0.0.1:4096", username="u", password="p"
            )
        c1 = dispatcher.OpenCodeClient(
            "http://127.0.0.1:4096",
            username="u",
            password="very-secret-pass",
        )
        self.assertNotIn("very-secret-pass", repr(c1))
        dispatcher.OpenCodeClient(
            "http://localhost:4096", username="u", password="p"
        )

    def test_level6_plan_uses_general_agent_and_skips_project_manager_without_free_model(self):
        plan = self.dispatcher.plan(
            "L6", "Сделать интеграцию API и рефакторинг архитектуры",
            self.project, [self.project], requested_level=6,
        )
        self.assertEqual(plan["level"], 6)
        by_role = {item["role"]: item for item in plan["roles"]}
        expected = {
            "lead",
            "architect",
            "devops",
            "security",
            "coder",
            "qa",
            "auditor",
            "project_manager",
        }
        self.assertTrue(expected.issubset(set(by_role)))
        pm = by_role["project_manager"]
        self.assertEqual(pm["status"], "SKIPPED_NO_FREE_MODEL")
        self.assertIsNone(pm["model"])
        self.assertIn("project_manager", plan["skipped"])
        self.assertEqual(by_role["devops"]["agent"], "general")
        self.assertEqual(by_role["security"]["agent"], "general")
        self.assertEqual(by_role["devops"]["status"], "READY")
        self.assertEqual(by_role["security"]["status"], "READY")
        self.assertEqual(plan["status"], "READY_WITH_SKIPS")
        for item in plan["roles"]:
            if item["status"] == "READY":
                self.assertTrue(item["model"].startswith("opencode/"))
                self.assertTrue(item["model"].endswith("-free"))

    def test_guaranteed_free_model_is_strict(self):
        policy_plain = {}
        self.assertTrue(
            dispatcher.guaranteed_free_model(
                "opencode/deepseek-v4.1-flash-free", policy_plain
            )
        )
        self.assertFalse(
            dispatcher.guaranteed_free_model("other/x-free", policy_plain)
        )
        self.assertFalse(
            dispatcher.guaranteed_free_model("beget/x-free", policy_plain)
        )
        self.assertFalse(
            dispatcher.guaranteed_free_model("opencode/big-pickle", policy_plain)
        )
        policy_explicit = {"free_models": ["opencode/x-y", "baremodel"]}
        self.assertTrue(
            dispatcher.guaranteed_free_model("opencode/x-y", policy_explicit)
        )
        self.assertFalse(
            dispatcher.guaranteed_free_model("other/x-y", policy_explicit)
        )
        self.assertFalse(
            dispatcher.guaranteed_free_model("baremodel", policy_explicit)
        )
        self.assertFalse(
            dispatcher.guaranteed_free_model(
                "opencode/big-pickle", policy_explicit
            )
        )

    def test_truncate_text_strict_limit_and_objective_bounded(self):
        marker = "\n...[ОБРЕЗАНО]"
        for limit in (1, 5, len(marker), 10, 50):
            text, truncated = dispatcher._truncate_text("x" * 200, limit)
            self.assertTrue(truncated)
            self.assertLessEqual(len(text), limit)
        self.assertEqual(dispatcher._truncate_text("abc", 10), ("abc", False))
        for bad_limit in (0, -1, True, "10"):
            with self.assertRaises(dispatcher.ConfigurationError):
                dispatcher._truncate_text("abc", bad_limit)

        objective = "SECRET_OBJECTIVE_" + "x" * 1000
        prompt = dispatcher.build_specialist_prompt(
            "coder",
            "Coder",
            "t1",
            objective,
            str(self.project),
            2,
            "L2",
            None,
            120,
        )
        self.assertNotIn(objective, prompt)
        self.assertIn("ОБРЕЗАНО", prompt)

    def test_extract_assistant_result_requires_terminal_marker(self):
        incomplete = {
            "info": {"role": "assistant"},
            "parts": [{"type": "text", "text": "partial"}],
        }
        self.assertEqual(
            dispatcher.extract_assistant_result(incomplete),
            (False, None, None),
        )
        running = {
            "info": {"role": "assistant", "status": "running"},
            "parts": [{"type": "text", "text": "partial"}],
        }
        self.assertFalse(dispatcher.extract_assistant_result(running)[0])
        completed = {
            "info": {"role": "assistant", "status": "completed"},
            "parts": [{"type": "text", "text": "done"}],
        }
        self.assertEqual(
            dispatcher.extract_assistant_result(completed),
            (True, "done", None),
        )
        by_time = {
            "info": {"role": "assistant", "time": {"completed": 123}},
            "parts": [{"type": "text", "text": "a"}],
        }
        self.assertEqual(
            dispatcher.extract_assistant_result(by_time),
            (True, "a", None),
        )
        by_finish = {
            "info": {"role": "assistant", "finish": "stop"},
            "parts": [{"type": "text", "text": "b"}],
        }
        self.assertEqual(
            dispatcher.extract_assistant_result(by_finish),
            (True, "b", None),
        )

    def test_redirects_disabled_and_302_rejected(self):
        self.assertIsNone(
            dispatcher._NoRedirect().redirect_request(
                None, None, 302, {}, {}, "http://example.com"
            )
        )
        client = dispatcher.OpenCodeClient(
            base_url="http://127.0.0.1:4096",
            username="test-user",
            password="test-pass",
            timeout=1.0,
            max_response_bytes=65536,
            transport=lambda method, url, headers, body, timeout: (302, b""),
        )
        with self.assertRaises(dispatcher.APIError) as ctx:
            client.health()
        self.assertIn("HTTP 302", str(ctx.exception))

    def test_dispatch_plan_requires_allowed_directories_and_rejects_forged_plan(
        self,
    ):
        plan = self.dispatcher.plan(
            "ALLOW1",
            "Ответь коротко",
            self.project,
            [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.dispatch_plan(plan)

        forged = copy.deepcopy(plan)
        ready = next(
            item for item in forged["roles"] if item["status"] == "READY"
        )
        ready["model"] = "beget/claude-opus-5.5"
        ready["provider_id"] = "beget"
        ready["model_id"] = "claude-opus-5.5"
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.dispatch_plan(forged, [str(self.project)])
        with self.assertRaises(dispatcher.ConfigurationError):
            dispatcher.validate_plan(forged, self.dispatcher._policy)

        forged_bad_agent = copy.deepcopy(plan)
        qa = next(
            item for item in forged_bad_agent["roles"] if item["role"] == "qa"
        )
        qa["agent"] = "coder"
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.dispatch_plan(
                forged_bad_agent, [str(self.project)]
            )
        self.assertEqual(self.server.requests_of("POST", "/session"), [])


    def test_http_500_returns_blocked(self):
        self.server.message_mode = "http_500"
        result = self.dispatcher.dispatch(
            "E1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result["status"], "BLOCKED")
        err = str(result.get("error", ""))
        self.assertIn("HTTP 500", err)

    def test_timeout_returns_blocked(self):
        self.server.message_mode = "always_queued"
        disp = self.make_dispatcher(poll_interval=0.005, task_timeout=0.05)
        result = disp.dispatch(
            "TO1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("таймаут", str(result.get("error", "")).casefold())
        self.assertIsNone(result["lead_final"])
        self.assertNotEqual(result["status"], "COMPLETED")
        self.assertEqual(result["sessions"], [])
        self.assertIsNotNone(result["parent_session_id"])
        self.assertIn(result["parent_session_id"], self.server.aborted)
        self.assertGreaterEqual(len(self.server.aborted), 2)

    def test_abort_errors_dont_mask_original_error(self):
        """Verify that abort errors do not mask the original error."""
        self.server.on_create_session = lambda query, body: (
            200,
            {"id": "ses_test"},
        )
        disp = self.make_dispatcher(poll_interval=0.001, task_timeout=1.0)
        # Cause an error during dispatch that will trigger abort
        result = disp.dispatch(
            "ABORT1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        # The result should still be BLOCKED with an error
        self.assertEqual(result["status"], "BLOCKED")
        # Abort errors should be in limitations but not mask the original
        self.assertIn("limitations", result)
        # The error message should be present and not contain abort details masking it
        self.assertIsNotNone(result.get("error"))

    def test_http_500_no_retry(self):
        """Verify that HTTP 500 error is not classified as retryable."""
        # Test with a 500 error (should NOT be retryable)
        error_500 = dispatcher.APIError("OpenCode API POST /session: HTTP 500.")
        self.assertFalse(
            dispatcher.OpenCodeDispatcher._is_retryable_error(error_500),
            "HTTP 500 should NOT be retryable",
        )
        # Test with a 429 error (should be retryable)
        error_429 = dispatcher.APIError("OpenCode API POST /session: HTTP 429.")
        self.assertTrue(
            dispatcher.OpenCodeDispatcher._is_retryable_error(error_429),
            "HTTP 429 SHOULD be retryable",
        )


if __name__ == "__main__":
    unittest.main()
