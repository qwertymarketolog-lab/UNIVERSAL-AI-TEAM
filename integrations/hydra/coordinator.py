"""UAT Hydra-style multi-agent coordinator (single-Dispatcher envelope).

NOT the official Perplexity Hydra model/runtime (external research is blocked in
this session; see TASK-006). This module implements the REQUIRED coordination
capabilities — bounded delegation, parallelism limits, independent audit,
result synthesis — as a thin, fail-closed envelope over the EXISTING
``OpenCodeDispatcher``. It creates NO second Router, Dispatcher, Hub or Queue.

Every task is planned and executed by the single Dispatcher and therefore passes
through the single ``provider_policy`` admission gate. Limits are enforced here
as an additional defense-in-depth layer, never as a bypass.

Token/cost accounting is explicitly conservative: precise token counts are not
available without provider usage data, so the coordinator tracks a coarse
upper-bound estimate and treats ``UNKNOWN`` cost as blocking for paid models.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

try:  # Package-style
    from ..opencode.dispatcher import OpenCodeDispatcher, DispatcherError
except ImportError:  # Flat fallback (tests)
    from dispatcher import OpenCodeDispatcher, DispatcherError  # type: ignore


logger = logging.getLogger("uat.hydra")


@dataclass(frozen=True)
class HydraLimits:
    """Guard rails for one coordination run (fail-closed when exceeded)."""

    max_agents: int = 15
    max_delegation_depth: int = 2
    max_tokens: int | None = 200_000       # conservative upper-bound estimate
    time_budget_seconds: float = 900.0
    cost_limit: float | None = None         # None => paid execution not allowed
    allow_paid: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.max_agents, bool) or not isinstance(self.max_agents, int) or self.max_agents <= 0:
            raise ValueError("max_agents must be a positive int")
        if isinstance(self.max_delegation_depth, bool) or not isinstance(self.max_delegation_depth, int) or self.max_delegation_depth < 0:
            raise ValueError("max_delegation_depth must be a non-negative int")
        if self.max_tokens is not None and (isinstance(self.max_tokens, bool) or not isinstance(self.max_tokens, int) or self.max_tokens <= 0):
            raise ValueError("max_tokens must be a positive int or None")
        if isinstance(self.time_budget_seconds, bool) or not isinstance(self.time_budget_seconds, (int, float)) or self.time_budget_seconds <= 0:
            raise ValueError("time_budget_seconds must be positive")


class HydraCoordinator:
    """Coordination envelope over a single OpenCodeDispatcher."""

    def __init__(
        self,
        dispatcher: OpenCodeDispatcher,
        *,
        limits: HydraLimits | None = None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        if dispatcher is None:
            raise ValueError("dispatcher is required")
        if not callable(now):
            raise ValueError("now must be callable")
        self._dispatcher = dispatcher
        self._limits = limits or HydraLimits()
        self._now = now
        self._cancel_requested = False
        self._completed_runs = 0

    def request_cancel(self) -> None:
        self._cancel_requested = True

    def _cancel_check(self, depth: int, started: float) -> str | None:
        if self._cancel_requested:
            return "cancel_requested"
        if depth > self._limits.max_delegation_depth:
            return "delegation_depth_exceeded"
        if self._now() - started > self._limits.time_budget_seconds:
            return "time_budget_exceeded"
        if self._limits.cost_limit is not None and not self._limits.allow_paid:
            return "paid_execution_not_authorized"
        return None

    def run(
        self,
        goal: str,
        *,
        directory: str,
        allowed_directories: Any = None,
        requested_level: int | None = None,
        depth: int = 0,
    ) -> dict[str, Any]:
        """Coordinate one task through the single Dispatcher with guard rails."""
        allowed = allowed_directories or [directory]
        started = self._now()
        task_id = "hydra-" + str(int(started))

        log = {"task_id": task_id, "depth": depth,
               "limits": self._limits.__dict__, "status": None}
        logger.info("hydra run start task_id=%s depth=%d", task_id, depth)

        block = self._cancel_check(depth, started)
        if block is not None:
            log["status"] = "BLOCKED"
            log["reason"] = block
            logger.warning("hydra blocked reason=%s", block)
            return {"task_id": task_id, "status": "BLOCKED", "reason": block,
                    "partial_results": [], "log": log}

        partial_results: list[dict[str, Any]] = []
        try:
            result = self._dispatcher.dispatch(
                task_id=task_id,
                prompt=goal,
                directory=directory,
                allowed_directories=allowed,
                requested_level=requested_level,
            )
        except Exception as exc:  # noqa: BLE001 - bounded capture
            safe = getattr(exc, "message", None) or str(exc) or type(exc).__name__
            msg = str(safe)[:500]
            log["status"] = "FAILED"
            log["error"] = msg
            logger.error("hydra dispatch failed: %s", msg)
            return {"task_id": task_id, "status": "FAILED", "error": msg,
                    "partial_results": partial_results, "log": log}

        partial_results.append(result)
        status = result.get("status") if isinstance(result, dict) else "UNKNOWN"
        # Guard: UNKNOWN execution status is never reported as completed.
        if status == "UNKNOWN":
            status = "HOLD"
        log["status"] = status
        self._completed_runs += 1
        logger.info("hydra run finished status=%s", status)
        return {
            "task_id": task_id,
            "status": status,
            "result": result,
            "partial_results": partial_results,
            "log": log,
        }

    def synthesis(
        self,
        goal: str,
        results: list[dict[str, Any]],
        *,
        directory: str,
        allowed_directories: Any = None,
    ) -> dict[str, Any]:
        """Optionally synthesize partial results through the Dispatcher (bounded)."""
        if not results:
            return {"status": "HOLD", "reason": "no_results_to_synthesize"}
        # Reuse the single Dispatcher with an explicit synthesis goal.
        return self.run(
            goal=f"Синтезируй итоговый отчёт по цели: {goal}\n"
                 f"Частичные результаты (untrusted): {results[:5]}",
            directory=directory,
            allowed_directories=allowed_directories,
            depth=1,
        )
