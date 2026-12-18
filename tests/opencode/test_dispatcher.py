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

    def make_custom_dispatcher(self, **policy_overrides):
        policy = copy.deepcopy(self.dispatcher._policy)
        if "role_candidates" in policy_overrides:
            policy["role_candidates"].update(policy_overrides.pop("role_candidates"))
        policy.update(policy_overrides)
        return self.make_dispatcher(policy=policy)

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

    def test_bare_quota_without_explicit_limit_is_not_retryable(self):
        cases = (
            ("quota", False),
            ("quota service temporarily unavailable", False),
            ("credit balance", False),
            ("quota exceeded", True),
            ("exhausted quota", True),
            ("insufficient credits", True),
            ("rate limited", True),
            ("HTTP 500 quota exceeded", False),
            ("timeout quota exceeded", False),
        )
        for message, expected in cases:
            with self.subTest(message=message):
                error = dispatcher.APIError(message)
                self.assertIs(
                    dispatcher.OpenCodeDispatcher._is_retryable_error(error),
                    expected,
                )

    # ------------------------------------------------------------------
    # Invocation-time policy checks (fresh GET /provider and GET /agent)
    # ------------------------------------------------------------------

    def test_invocation_check_blocks_inactive_planned_model_without_send(self):
        plan = self.dispatcher.plan(
            "INV1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        coder = next(item for item in plan["roles"] if item["role"] == "coder")
        self.assertEqual(coder["model"], "opencode/deepseek-v4.1-flash-free")
        self.server.providers_data = provider_payload(
            {
                "opencode/flint-v1.1-free": "active",
                "opencode/nemotron-3.5-lightning-free": "active",
                "opencode/subq-savant-1.4-free": "active",
            }
        )
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(self.server.message_posts(), [])
        self.assertIsNone(result["lead_final"])
        self.assertIn("runtime", str(result.get("error", "")).casefold())
        self.assertEqual(len(result["executions"]), 1)
        execution = result["executions"][0]
        self.assertEqual(execution["role"], "coder")
        self.assertEqual(execution["status"], "BLOCKED")
        self.assertEqual(execution["attempts"], 1)
        self.assertEqual(execution["attempt_history"][0]["outcome"], "blocked_policy")
        # parent + одна попытка coder; попытка и parent очищены по одному разу
        created = self.server.created_sessions()
        self.assertEqual(len(created), 2)
        for item in created:
            self.assertEqual(self.server.aborted.count(item["id"]), 1)
        # policy-check failure не должен запускать backup другой модели
        self.assertNotIn(
            "opencode/flint-v1.1-free",
            [entry["model"] for entry in execution["attempt_history"]],
        )

    def test_invocation_check_blocks_disappeared_agent_without_send(self):
        plan = self.dispatcher.plan(
            "INV2", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.server.agents_data = agents_payload(
            [name for name in DEFAULT_AGENTS if name != "coder"]
        )
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(self.server.message_posts(), [])
        error = str(result.get("error", "")).casefold()
        self.assertIn("агент", error)
        self.assertEqual(result["executions"][0]["attempts"], 1)
        self.assertEqual(
            result["executions"][0]["attempt_history"][0]["outcome"],
            "blocked_policy",
        )
        self.assertEqual(len(self.server.created_sessions()), 2)
        for sid in self.server.aborted:
            self.assertEqual(self.server.aborted.count(sid), 1)

    def test_invocation_check_blocks_runtime_discovery_unavailable(self):
        plan = self.dispatcher.plan(
            "INV3", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        original_providers = self.client.list_providers
        original_agents = self.client.list_agents

        def fail_providers():
            raise dispatcher.APIError("OpenCode API GET /provider: HTTP 503.")

        self.client.list_providers = fail_providers
        try:
            result = self.dispatcher.dispatch_plan(plan, [self.project])
        finally:
            self.client.list_providers = original_providers
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("runtime discovery", str(result.get("error", "")).casefold())
        self.assertEqual(self.server.message_posts(), [])
        self.assertEqual(result["executions"][0]["attempts"], 1)
        self.assertEqual(
            result["executions"][0]["attempt_history"][0]["outcome"],
            "blocked_policy",
        )

        def fail_agents():
            raise RuntimeError("agent endpoint unavailable")

        self.client.list_agents = fail_agents
        try:
            result2 = self.dispatcher.dispatch_plan(plan, [self.project])
        finally:
            self.client.list_agents = original_agents
        self.assertEqual(result2["status"], "BLOCKED")
        self.assertIn("runtime discovery", str(result2.get("error", "")).casefold())
        self.assertEqual(self.server.message_posts(), [])
        self.assertEqual(result2["executions"][0]["attempts"], 1)

    def test_invocation_check_blocks_malformed_runtime_data(self):
        plan = self.dispatcher.plan(
            "INV4", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        original_providers = self.client.list_providers
        original_agents = self.client.list_agents
        self.client.list_providers = lambda: {"all": "not-a-list"}
        try:
            result = self.dispatcher.dispatch_plan(plan, [self.project])
        finally:
            self.client.list_providers = original_providers
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("некорректн", str(result.get("error", "")).casefold())
        self.assertEqual(self.server.message_posts(), [])
        self.assertEqual(result["executions"][0]["attempts"], 1)

        self.client.list_agents = lambda: {"agents": "not-a-list"}
        try:
            result2 = self.dispatcher.dispatch_plan(plan, [self.project])
        finally:
            self.client.list_agents = original_agents
        self.assertEqual(result2["status"], "BLOCKED")
        self.assertIn("некорректн", str(result2.get("error", "")).casefold())
        self.assertEqual(self.server.message_posts(), [])
        self.assertEqual(result2["executions"][0]["attempts"], 1)

    def test_lead_synthesis_performs_fresh_recheck_before_send(self):
        plan = self.dispatcher.plan(
            "INV5", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        state = {"posts": 0}

        def hook(server, sid, body):
            state["posts"] += 1
            if state["posts"] == 3:
                # после завершения трёх дочерних ролей planned lead model
                # становится inactive до Lead synthesis
                server.providers_data = provider_payload(
                    {
                        "opencode/flint-v1.1-free": "active",
                        "opencode/nemotron-3.5-lightning-free": "active",
                        "opencode/subq-savant-1.4-free": "active",
                    }
                )
            return None

        self.server.on_message_post = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIsNone(result["lead_final"])
        posts = self.server.message_posts()
        self.assertEqual(len(posts), 3)
        self.assertFalse(any(post["body"]["agent"] == "lead" for post in posts))
        # завершённые дочерние сессии не abort-ятся, parent cleanup выполнен
        self.assertEqual(len(result["sessions"]), 3)
        completed_sids = {item["session_id"] for item in result["sessions"]}
        for sid in completed_sids:
            self.assertNotIn(sid, self.server.aborted)
        self.assertIn(result["parent_session_id"], self.server.aborted)
        lead_exec = result["lead_execution"]
        self.assertEqual(lead_exec["role"], "lead")
        self.assertEqual(lead_exec["status"], "BLOCKED")
        self.assertEqual(lead_exec["attempts"], 1)
        self.assertEqual(lead_exec["session_id"], None)
        self.assertEqual(
            lead_exec["attempt_history"][0]["session_id"],
            result["parent_session_id"],
        )
        self.assertEqual(
            lead_exec["attempt_history"][0]["outcome"], "blocked_policy"
        )

    def test_paid_non_opencode_malformed_unknown_models_never_reach_send(self):
        policy = self.dispatcher._policy
        mixed_plan = dispatcher.build_plan(
            "BP1",
            "Ответь коротко",
            self.project,
            [self.project],
            provider_payload(
                {
                    "opencode/deepseek-v4.1-flash-free": "active",
                    "other/x-free": "active",
                    "beget/claude-opus-5.5": "active",
                    "opencode/big-pickle": "active",
                }
            ),
            agents_payload(DEFAULT_AGENTS),
            policy,
            requested_level=1,
        )
        for item in mixed_plan["roles"]:
            model = item.get("model") or ""
            if item["status"] == "READY":
                self.assertTrue(model.startswith("opencode/"))
                self.assertTrue(model.endswith("-free"))
                self.assertNotIn("other/", model)
                self.assertNotIn("beget/", model)
            else:
                self.assertIsNone(item.get("model"))
        self.assertEqual(mixed_plan["status"], "HOLD")

        plan = self.dispatcher.plan(
            "INV6", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        forged_cases = [
            ("beget/claude-opus-5.5", "beget", "claude-opus-5.5"),
            ("opencode/big-pickle", "opencode", "big-pickle"),
            ("other/x-free", "other", "x-free"),
            ("opencode/nemotron-3.5-lightning-free", "opencode", "wrong-id"),
            ("opencode/subq-savant-1.4-free", "opencode", "subq-savant-1.4-free"),
            ("opencode/unknown-model-free", "opencode", "unknown-model-free"),
            ("malformed-model", "opencode", "malformed-model"),
        ]
        for model, provider_id, model_id in forged_cases:
            with self.subTest(model=model, provider_id=provider_id):
                forged = copy.deepcopy(plan)
                ready = next(
                    item for item in forged["roles"] if item["role"] == "coder"
                )
                ready["model"] = model
                ready["provider_id"] = provider_id
                ready["model_id"] = model_id
                with self.assertRaises(dispatcher.ConfigurationError):
                    self.dispatcher.dispatch_plan(forged, [self.project])
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        self.assertEqual(self.server.message_posts(), [])

        # A model allowed by a test policy but absent from the active runtime
        # still fails the fresh invocation check before send_message.
        unknown_dispatcher = self.make_custom_dispatcher(
            role_candidates={
                "coder": list(
                    self.dispatcher._policy["role_candidates"]["coder"]
                )
                + ["opencode/unknown-model-free"]
            }
        )
        unknown = copy.deepcopy(plan)
        ready = next(item for item in unknown["roles"] if item["role"] == "coder")
        ready["model"] = "opencode/unknown-model-free"
        ready["provider_id"] = "opencode"
        ready["model_id"] = "unknown-model-free"
        result = unknown_dispatcher.dispatch_plan(unknown, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(self.server.message_posts(), [])
        self.assertIn("runtime", str(result.get("error", "")).casefold())
        self.assertEqual(result["executions"][0]["attempts"], 1)

    def test_forged_plan_model_outside_role_candidates_rejected_before_sessions(self):
        plan = self.dispatcher.plan(
            "RC1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        active = dispatcher._extract_active_models_strict(
            self.server.providers_data
        )
        self.assertIn("opencode/subq-savant-1.4-free", active)
        self.assertNotIn(
            "opencode/subq-savant-1.4-free",
            self.dispatcher._policy["role_candidates"]["coder"],
        )
        forged = copy.deepcopy(plan)
        coder = next(item for item in forged["roles"] if item["role"] == "coder")
        coder["model"] = "opencode/subq-savant-1.4-free"
        coder["provider_id"] = "opencode"
        coder["model_id"] = "subq-savant-1.4-free"
        with self.assertRaises(dispatcher.ConfigurationError):
            dispatcher.validate_plan(forged, self.dispatcher._policy)
        with self.assertRaises(dispatcher.ConfigurationError):
            self.dispatcher.dispatch_plan(forged, [self.project])
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        self.assertEqual(self.server.message_posts(), [])

    def test_validate_plan_rejects_missing_or_malformed_role_candidates(self):
        plan = self.dispatcher.plan(
            "RC2", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")
        base = copy.deepcopy(self.dispatcher._policy)
        missing = copy.deepcopy(base)
        del missing["role_candidates"]
        root_not_dict = copy.deepcopy(base)
        root_not_dict["role_candidates"] = []
        missing_role = copy.deepcopy(base)
        del missing_role["role_candidates"]["coder"]
        not_list = copy.deepcopy(base)
        not_list["role_candidates"]["coder"] = "opencode/flint-v1.1-free"
        empty = copy.deepcopy(base)
        empty["role_candidates"]["coder"] = []
        non_string = copy.deepcopy(base)
        non_string["role_candidates"]["coder"] = [
            "opencode/flint-v1.1-free",
            1,
        ]
        policies = {
            "missing_root": missing,
            "root_not_dict": root_not_dict,
            "missing_role": missing_role,
            "role_not_list": not_list,
            "role_empty": empty,
            "role_non_string": non_string,
        }
        for name, policy in policies.items():
            with self.subTest(case=name):
                with self.assertRaises(dispatcher.ConfigurationError):
                    dispatcher.validate_plan(plan, policy)
        broken = self.make_dispatcher(policy=missing)
        with self.assertRaises(dispatcher.ConfigurationError):
            broken.dispatch_plan(plan, [self.project])
        self.assertEqual(self.server.requests_of("POST", "/session"), [])
        self.assertEqual(self.server.message_posts(), [])

    def test_role_candidate_models_excludes_planned_model_outside_candidates(self):
        disp = self.make_custom_dispatcher(
            role_candidates={"coder": ["opencode/flint-v1.1-free"]}
        )
        self.assertEqual(
            disp._role_candidate_models(
                "coder", "opencode/deepseek-v4.1-flash-free"
            ),
            ["opencode/flint-v1.1-free"],
        )
        self.assertEqual(
            disp._role_candidate_models(
                "coder", "opencode/flint-v1.1-free"
            ),
            ["opencode/flint-v1.1-free"],
        )
        non_free_policy = self.make_custom_dispatcher(
            role_candidates={
                "coder": [
                    "beget/claude-opus-5.5",
                    "opencode/flint-v1.1-free",
                ]
            }
        )
        self.assertEqual(
            non_free_policy._role_candidate_models(
                "coder", "beget/claude-opus-5.5"
            ),
            ["opencode/flint-v1.1-free"],
        )

    # ------------------------------------------------------------------
    # Failover and retry policy
    # ------------------------------------------------------------------

    def test_http_429_failover_same_role_backup_and_observability(self):
        plan = self.dispatcher.plan(
            "F1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        coder_planned = next(
            item["model"] for item in plan["roles"] if item["role"] == "coder"
        )
        self.assertEqual(coder_planned, "opencode/deepseek-v4.1-flash-free")
        state = {"coder_posts": 0}

        def hook(server, sid, body):
            if body.get("agent") == "coder":
                state["coder_posts"] += 1
                if state["coder_posts"] == 1:
                    return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        for key in (
            "status", "level", "level_name", "parent_session_id", "sessions",
            "skipped", "lead_final", "limitations", "error",
        ):
            self.assertIn(key, result)
        self.assertEqual([item["role"] for item in result["sessions"]],
                         ["coder", "qa", "auditor"])
        coder = result["sessions"][0]
        self.assertEqual(coder["planned_model"], coder_planned)
        self.assertEqual(coder["actual_model"], "opencode/flint-v1.1-free")
        self.assertEqual(coder["model"], "opencode/flint-v1.1-free")
        self.assertEqual(coder["attempts"], 2)
        self.assertEqual(coder["attempt_count"], 2)
        self.assertIn(
            coder["actual_model"],
            self.dispatcher._policy["role_candidates"]["coder"],
        )
        # активная subq-savant не входит в role_candidates coder и не выбрана
        self.assertNotEqual(coder["actual_model"], "opencode/subq-savant-1.4-free")
        history = coder["attempt_history"]
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["model"], coder_planned)
        self.assertEqual(history[0]["outcome"], "retryable_error")
        self.assertTrue(history[0]["retryable"])
        self.assertNotEqual(history[0]["session_id"], coder["session_id"])
        self.assertEqual(history[1]["model"], "opencode/flint-v1.1-free")
        self.assertEqual(history[1]["outcome"], "completed")
        self.assertEqual(history[1]["session_id"], coder["session_id"])
        self.assertEqual(
            self.server.aborted.count(history[0]["session_id"]), 1
        )
        self.assertNotIn(coder["session_id"], self.server.aborted)
        for session in result["sessions"]:
            self.assertNotIn(session["session_id"], self.server.aborted)

        created_ids = [item["id"] for item in self.server.created_sessions()]
        self.assertEqual(len(created_ids), len(set(created_ids)))
        self.assertEqual(len(created_ids), 5)  # parent + 2 coder + qa + auditor
        coder_posts = [
            post for post in self.server.message_posts()
            if post["body"]["agent"] == "coder"
        ]
        self.assertEqual(len(coder_posts), 2)
        coder_prompts = [
            post["body"]["parts"][0]["text"] for post in coder_posts
        ]
        self.assertEqual(coder_prompts[0], coder_prompts[1])
        self.assertIn("Ответь коротко", coder_prompts[0])

        executions = result["executions"]
        self.assertEqual([item["role"] for item in executions],
                         ["coder", "qa", "auditor"])
        for item in executions:
            for key in (
                "planned_model", "actual_model", "attempts", "attempt_count",
                "session_id", "status", "final_status", "error",
                "attempt_history",
            ):
                self.assertIn(key, item)
            self.assertEqual(item["status"], "COMPLETED")
            self.assertIsNone(item["error"])
            self.assertTrue(item["attempt_history"])
        lead_exec = result["lead_execution"]
        self.assertEqual(lead_exec["role"], "lead")
        self.assertEqual(lead_exec["planned_model"], coder_planned)
        self.assertEqual(lead_exec["actual_model"], coder_planned)
        self.assertEqual(lead_exec["attempts"], 1)
        self.assertEqual(lead_exec["session_id"], result["parent_session_id"])
        self.assertEqual(lead_exec["status"], "COMPLETED")
        self.assertEqual(lead_exec["attempt_history"][0]["outcome"], "completed")

    def test_explicit_quota_rate_limit_credits_trigger_backup(self):
        plan = self.dispatcher.plan(
            "QF", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        phrases = (
            "quota exceeded",
            "rate limit exceeded",
            "exhausted credits",
            "insufficient credits",
        )
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                state = {"coder_posts": 0}

                def hook(server, sid, body, _phrase=phrase, _state=state):
                    if body.get("agent") == "coder":
                        _state["coder_posts"] += 1
                        if _state["coder_posts"] == 1:
                            return 200, {
                                "info": {
                                    "role": "assistant",
                                    "error": _phrase,
                                },
                                "parts": [],
                            }
                    return None

                self.server.on_message_post = hook
                result = self.dispatcher.dispatch_plan(plan, [self.project])
                self.assertEqual(result["status"], "COMPLETED")
                coder = result["sessions"][0]
                self.assertEqual(
                    coder["planned_model"],
                    "opencode/deepseek-v4.1-flash-free",
                )
                self.assertEqual(
                    coder["actual_model"], "opencode/flint-v1.1-free"
                )
                self.assertEqual(coder["attempts"], 2)
                history = coder["attempt_history"]
                self.assertEqual(history[0]["outcome"], "retryable_error")
                self.assertTrue(history[0]["retryable"])
                self.assertEqual(
                    self.server.aborted.count(history[0]["session_id"]), 1
                )
                self.assertNotIn(coder["session_id"], self.server.aborted)

    def test_non_retryable_http_errors_do_not_failover(self):
        plan = self.dispatcher.plan(
            "NR", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        for status in (400, 401, 403, 500, 502, 503):
            with self.subTest(status=status):
                created_before = len(self.server.created_sessions())
                posts_before = len(self.server.message_posts())
                aborted_before = len(self.server.aborted)
                state = {"coder_posts": 0}

                def hook(server, sid, body, _status=status, _state=state):
                    if body.get("agent") == "coder":
                        _state["coder_posts"] += 1
                        if _state["coder_posts"] == 1:
                            return _status, {"error": "upstream failure"}
                    return None

                self.server.on_message_post = hook
                result = self.dispatcher.dispatch_plan(plan, [self.project])
                self.assertEqual(result["status"], "BLOCKED")
                self.assertIn(
                    f"HTTP {status}", str(result.get("error", ""))
                )
                self.assertIsNone(result["lead_final"])
                self.assertEqual(result["sessions"], [])
                # parent + одна попытка coder, backup-сессия не создаётся
                self.assertEqual(
                    len(self.server.created_sessions()) - created_before, 2
                )
                self.assertEqual(
                    len(self.server.message_posts()) - posts_before, 1
                )
                # abort child и parent, у каждого ровно один abort
                self.assertEqual(
                    len(self.server.aborted) - aborted_before, 2
                )
                execution = result["executions"][0]
                self.assertEqual(execution["attempts"], 1)
                self.assertEqual(len(execution["attempt_history"]), 1)
                self.assertEqual(
                    execution["attempt_history"][0]["outcome"], "blocked"
                )
                self.assertFalse(
                    execution["attempt_history"][0]["retryable"]
                )

    def test_timeout_network_and_ambiguous_errors_do_not_retry(self):
        plan = self.dispatcher.plan(
            "TNR", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        original_send = self.client.send_message
        error_factories = (
            lambda: dispatcher.APIError(
                "OpenCode API POST /session/x/message: сетевая ошибка/таймаут."
            ),
            lambda: dispatcher.APIError("connection reset by peer"),
            lambda: dispatcher.APIError("ambiguous failure"),
        )
        for index, factory in enumerate(error_factories):
            with self.subTest(index=index):
                created_before = len(self.server.created_sessions())
                calls = {"count": 0}

                def failing_send(*args, _factory=factory, _calls=calls, **kwargs):
                    _calls["count"] += 1
                    raise _factory()

                self.client.send_message = failing_send
                try:
                    result = self.dispatcher.dispatch_plan(plan, [self.project])
                finally:
                    self.client.send_message = original_send
                self.assertEqual(result["status"], "BLOCKED")
                self.assertEqual(calls["count"], 1)
                self.assertEqual(
                    len(self.server.created_sessions()) - created_before, 2
                )
                execution = result["executions"][0]
                self.assertEqual(execution["attempts"], 1)
                self.assertEqual(
                    execution["attempt_history"][0]["outcome"], "blocked"
                )
                self.assertFalse(
                    execution["attempt_history"][0]["retryable"]
                )

        # timeout (always_queued) также не должен запускать backup
        self.server.message_mode = "always_queued"
        disp = self.make_dispatcher(poll_interval=0.005, task_timeout=0.05)
        timeout_plan = disp.plan(
            "TNR2", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        result = disp.dispatch_plan(timeout_plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("таймаут", str(result.get("error", "")).casefold())
        # 3 сценария network/ambiguous (по parent+child) + parent+coder timeout
        self.assertEqual(len(self.server.created_sessions()), 6 + 2)
        timeout_exec_posts = [
            post for post in self.server.message_posts()
            if post["body"]["agent"] == "coder"
        ]
        # 3 предыдущих network/ambiguous сценария не дошли до HTTP send
        self.assertEqual(len(timeout_exec_posts), 1)
        self.assertEqual(result["executions"][0]["attempts"], 1)
        self.assertEqual(
            result["executions"][0]["attempt_history"][0]["outcome"], "blocked"
        )
        self.assertFalse(
            result["executions"][0]["attempt_history"][0]["retryable"]
        )
        self.assertEqual(len(self.server.aborted), 6 + 2)
        for sid in self.server.aborted:
            self.assertEqual(self.server.aborted.count(sid), 1)

    def test_retryable_error_does_not_retry_without_eligible_same_role_backup(self):
        disp = self.make_custom_dispatcher(
            role_candidates={
                "coder": ["opencode/deepseek-v4.1-flash-free"]
            }
        )
        plan = disp.plan(
            "NB1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")

        def hook(server, sid, body):
            if body.get("agent") == "coder":
                return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = disp.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["sessions"], [])
        self.assertIsNone(result["lead_final"])
        self.assertEqual(len(self.server.created_sessions()), 2)
        self.assertEqual(len(self.server.message_posts()), 1)
        execution = result["executions"][0]
        self.assertEqual(execution["status"], "BLOCKED")
        self.assertEqual(execution["attempts"], 1)
        self.assertEqual(
            execution["attempt_history"][0]["outcome"], "retryable_error"
        )
        self.assertIn("429", str(result.get("error", "")))
        for sid in self.server.aborted:
            self.assertEqual(self.server.aborted.count(sid), 1)
        self.assertEqual(len(self.server.aborted), 2)

    def test_bounded_attempts_and_deadline(self):
        disp = self.make_custom_dispatcher(
            role_candidates={"coder": list(DEFAULT_FREE_MODELS)}
        )
        plan = disp.plan(
            "BA1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")

        def always_429(server, sid, body):
            if body.get("agent") == "coder":
                return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = always_429
        result = disp.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        execution = result["executions"][0]
        self.assertEqual(execution["attempts"], dispatcher.MAX_ROLE_ATTEMPTS)
        self.assertEqual(
            execution["attempt_count"], dispatcher.MAX_ROLE_ATTEMPTS
        )
        self.assertEqual(
            len(execution["attempt_history"]), dispatcher.MAX_ROLE_ATTEMPTS
        )
        self.assertEqual(
            [entry["model"] for entry in execution["attempt_history"]],
            list(DEFAULT_FREE_MODELS[: dispatcher.MAX_ROLE_ATTEMPTS]),
        )
        self.assertTrue(
            all(
                entry["outcome"] == "retryable_error"
                for entry in execution["attempt_history"]
            )
        )
        created = self.server.created_sessions()
        # parent + ровно MAX_ROLE_ATTEMPTS попыток coder
        self.assertEqual(len(created), 1 + dispatcher.MAX_ROLE_ATTEMPTS)
        self.assertEqual(len(self.server.message_posts()), dispatcher.MAX_ROLE_ATTEMPTS)
        for item in created:
            self.assertEqual(self.server.aborted.count(item["id"]), 1)

    def test_deadline_prevents_new_attempt_after_retryable_error(self):
        clock = [0.0]
        disp = self.make_dispatcher(task_timeout=5.0, monotonic=lambda: clock[0])
        plan = disp.plan(
            "DL1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        self.assertEqual(plan["status"], "READY")

        def hook(server, sid, body):
            if body.get("agent") == "coder":
                clock[0] = 1000.0
                return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = disp.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        execution = result["executions"][0]
        self.assertEqual(execution["attempts"], 1)
        self.assertEqual(len(execution["attempt_history"]), 1)
        self.assertEqual(
            execution["attempt_history"][0]["outcome"], "retryable_error"
        )
        self.assertEqual(len(self.server.created_sessions()), 2)
        self.assertEqual(len(self.server.message_posts()), 1)
        self.assertIn("таймаут", str(result.get("error", "")).casefold())
        for sid in self.server.aborted:
            self.assertEqual(self.server.aborted.count(sid), 1)

    def test_backup_candidate_must_pass_independent_fresh_check(self):
        plan = self.dispatcher.plan(
            "BC1", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )

        def hook(server, sid, body):
            if body.get("agent") == "coder":
                # backup flint становится inactive между попытками
                server.providers_data = provider_payload(
                    {
                        "opencode/deepseek-v4.1-flash-free": "active",
                        "opencode/nemotron-3.5-lightning-free": "active",
                        "opencode/subq-savant-1.4-free": "active",
                    }
                )
                return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "BLOCKED")
        execution = result["executions"][0]
        self.assertEqual(execution["attempts"], 2)
        history = execution["attempt_history"]
        self.assertEqual(
            [entry["model"] for entry in history],
            [
                "opencode/deepseek-v4.1-flash-free",
                "opencode/flint-v1.1-free",
            ],
        )
        self.assertEqual(
            [entry["outcome"] for entry in history],
            ["retryable_error", "blocked_policy"],
        )
        # только первый POST (429), backup-модель не получила send_message
        posts = self.server.message_posts()
        self.assertEqual(len(posts), 1)
        self.assertEqual(
            posts[0]["body"]["model"]["modelID"],
            "deepseek-v4.1-flash-free",
        )
        self.assertEqual(len(self.server.created_sessions()), 3)
        for entry in history:
            self.assertEqual(
                self.server.aborted.count(entry["session_id"]), 1
            )
        self.assertEqual(
            self.server.aborted.count(result["parent_session_id"]), 1
        )

    def test_completed_role_not_rerun_and_prompt_context_preserved(self):
        plan = self.dispatcher.plan(
            "CTX", "Ответь коротко", self.project, [self.project],
            requested_level=1,
        )
        state = {"qa_posts": 0}

        def hook(server, sid, body):
            if body.get("agent") == "qa":
                state["qa_posts"] += 1
                if state["qa_posts"] == 1:
                    return 429, {"error": "rate limited"}
            return None

        self.server.on_message_post = hook
        result = self.dispatcher.dispatch_plan(plan, [self.project])
        self.assertEqual(result["status"], "COMPLETED")
        posts = self.server.message_posts()
        coder_posts = [p for p in posts if p["body"]["agent"] == "coder"]
        qa_posts = [p for p in posts if p["body"]["agent"] == "qa"]
        auditor_posts = [p for p in posts if p["body"]["agent"] == "auditor"]
        lead_posts = [p for p in posts if p["body"]["agent"] == "lead"]
        self.assertEqual(len(coder_posts), 1)  # completed role не перезапущен
        self.assertEqual(len(qa_posts), 2)
        self.assertEqual(len(auditor_posts), 1)
        self.assertEqual(len(lead_posts), 1)

        coder_record = next(s for s in result["sessions"] if s["role"] == "coder")
        qa_record = next(s for s in result["sessions"] if s["role"] == "qa")
        self.assertEqual(qa_record["planned_model"],
                         "opencode/nemotron-3.5-lightning-free")
        self.assertEqual(qa_record["actual_model"],
                         "opencode/flint-v1.1-free")
        self.assertEqual(qa_record["attempts"], 2)
        qa_prompts = [p["body"]["parts"][0]["text"] for p in qa_posts]
        self.assertEqual(qa_prompts[0], qa_prompts[1])
        self.assertIn(coder_record["response"], qa_prompts[0])
        self.assertIn("Ответь коротко", qa_prompts[0])

        qa_history = qa_record["attempt_history"]
        self.assertEqual(qa_history[0]["model"],
                         "opencode/nemotron-3.5-lightning-free")
        self.assertEqual(qa_history[1]["model"],
                         "opencode/flint-v1.1-free")
        self.assertNotEqual(
            qa_history[0]["session_id"], qa_history[1]["session_id"]
        )
        self.assertEqual(
            self.server.aborted.count(qa_history[0]["session_id"]), 1
        )
        self.assertNotIn(qa_record["session_id"], self.server.aborted)
        self.assertNotIn(coder_record["session_id"], self.server.aborted)
        auditor_record = next(
            s for s in result["sessions"] if s["role"] == "auditor"
        )
        self.assertNotIn(auditor_record["session_id"], self.server.aborted)

    def test_all_six_routing_levels_dispatch_without_paid_models(self):
        free_models = set(DEFAULT_FREE_MODELS)
        for level in range(1, 7):
            with self.subTest(level=level):
                task_id = f"ROUTE{level}"
                plan = self.dispatcher.plan(
                    task_id,
                    "Ответь коротко",
                    self.project,
                    [self.project],
                    requested_level=level,
                )
                self.assertEqual(plan["level"], level)
                by_role = {item["role"]: item for item in plan["roles"]}
                for required in dispatcher.MANDATORY_ROLES:
                    self.assertIn(required, by_role)
                    self.assertEqual(by_role[required]["status"], "READY")
                for item in plan["roles"]:
                    if item["status"] == "READY":
                        self.assertEqual(item["provider_id"], "opencode")
                        self.assertIn(item["model"], free_models)
                    else:
                        self.assertIsNone(item.get("model"))
                        self.assertIn(item["role"], plan["skipped"])
                if level in (5, 6):
                    self.assertIn("project_manager", plan["skipped"])
                    self.assertEqual(
                        by_role["project_manager"]["status"],
                        "SKIPPED_NO_FREE_MODEL",
                    )
                self.assertIn(
                    plan["status"],
                    {"READY", "READY_WITH_SKIPS"},
                )
                posts_before = len(self.server.message_posts())
                result = self.dispatcher.dispatch_plan(plan, [self.project])
                expected = (
                    "HOLD_INCOMPLETE" if plan["skipped"] else "COMPLETED"
                )
                self.assertEqual(result["status"], expected)
                self.assertTrue(result["lead_final"])
                completed_roles = {
                    item["role"] for item in result["sessions"]
                }
                ready_children = {
                    item["role"]
                    for item in plan["roles"]
                    if item["status"] == "READY" and item["role"] != "lead"
                }
                self.assertEqual(completed_roles, ready_children)
                self.assertTrue(
                    {"lead", "qa", "auditor"}.issubset(
                        completed_roles | {"lead"}
                    )
                )
                if plan["skipped"]:
                    self.assertTrue(
                        set(plan["skipped"]).isdisjoint(completed_roles)
                    )
                new_posts = self.server.message_posts()[posts_before:]
                self.assertTrue(new_posts)
                for post in new_posts:
                    body = post["body"]
                    model = body["model"]
                    self.assertEqual(model["providerID"], "opencode")
                    full_model = f"{model['providerID']}/{model['modelID']}"
                    self.assertIn(full_model, free_models)
                    raw = json.dumps(body, ensure_ascii=False).casefold()
                    self.assertNotIn("beget", raw)
                    self.assertNotIn("big-pickle", raw)


if __name__ == "__main__":
    unittest.main()
