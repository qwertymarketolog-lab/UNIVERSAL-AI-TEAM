"""Persistent per-task RUB budget accounting for Model Hub requests.

The ledger uses SQLite transactions so concurrent workers cannot reserve the
same remaining budget. A reservation is a conservative upper bound computed
before paid inference; settlement uses provider-reported token usage. Unknown
prices, missing task IDs, missing token limits, or missing usage fail closed.
"""
from __future__ import annotations

import json
from contextlib import closing
import math
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

ALLOWED_LIMITS_RUB = frozenset({30, 60, 90, 120})
TOKENS_PER_MILLION = 1_000_000
INPUT_OVERHEAD_TOKENS = 128
DEFAULT_MAX_OUTPUT_TOKENS = 4096
MAX_OUTPUT_TOKENS = 32768


class BudgetError(ValueError):
    """Raised when budget data is invalid or cannot be safely enforced."""


class BudgetExceeded(BudgetError):
    """Raised when a request cannot be reserved without exceeding its budget."""


@dataclass(frozen=True)
class BudgetSnapshot:
    task_id: str
    limit_rub: float
    spent_rub: float
    reserved_rub: float
    remaining_rub: float
    exhausted: bool


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    task_id: str
    amount_rub: float


def _money(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BudgetError("invalid_money_value")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise BudgetError("invalid_money_value")
    return round(result, 9)


def validate_limit(limit_rub: Any) -> int:
    if isinstance(limit_rub, bool) or not isinstance(limit_rub, int):
        raise BudgetError("budget_limit_must_be_integer")
    if limit_rub not in ALLOWED_LIMITS_RUB:
        raise BudgetError("budget_limit_not_allowed")
    return limit_rub


def estimate_request_cost(
    payload: Mapping[str, Any],
    *,
    input_price_rub_per_million: Any,
    output_price_rub_per_million: Any,
) -> tuple[float, int, int]:
    """Conservative upper bound: UTF-8 input bytes + overhead, bounded output.

    Requiring max_tokens makes the output side finite. One token per UTF-8 byte
    is deliberately conservative for byte-fallback tokenizers; providers must
    honor max_tokens. If they report usage above the reservation, the ledger
    records the actual charge and permanently marks the task over budget.
    """
    input_price = _money(input_price_rub_per_million)
    output_price = _money(output_price_rub_per_million)
    messages = payload.get("messages")
    if not isinstance(messages, list):
        raise BudgetError("messages_required_for_budget_estimate")
    # Tool schemas and structured-output instructions are part of the billed
    # prompt too. Include them in the conservative byte-based input bound.
    prompt_material = {"messages": messages}
    for key in ("tools", "tool_choice", "response_format"):
        if key in payload:
            prompt_material[key] = payload[key]
    try:
        input_bytes = len(json.dumps(prompt_material, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError):
        raise BudgetError("messages_not_serializable") from None
    input_tokens = max(1, input_bytes) + INPUT_OVERHEAD_TOKENS
    output_tokens = payload.get("max_tokens")
    if output_tokens is None:
        output_tokens = payload.get("max_completion_tokens")
    if isinstance(output_tokens, bool) or not isinstance(output_tokens, int):
        raise BudgetError("max_tokens_required_for_paid_request")
    if output_tokens < 1 or output_tokens > MAX_OUTPUT_TOKENS:
        raise BudgetError("max_tokens_out_of_range")
    amount = (input_tokens * input_price + output_tokens * output_price) / TOKENS_PER_MILLION
    return round(amount, 9), input_tokens, output_tokens


class TaskBudgetLedger:
    """SQLite-backed budget reservations, safe across threads and restarts."""

    def __init__(self, path: str | Path, *, now=time.time) -> None:
        self.path = str(path)
        self._now = now
        if self.path == ":memory:":
            raise BudgetError("persistent_budget_database_required")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS task_budgets (
                    task_id TEXT PRIMARY KEY,
                    limit_rub REAL NOT NULL,
                    spent_rub REAL NOT NULL DEFAULT 0,
                    reserved_rub REAL NOT NULL DEFAULT 0,
                    exhausted INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS budget_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL REFERENCES task_budgets(task_id),
                    amount_rub REAL NOT NULL,
                    actual_rub REAL,
                    state TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    settled_at REAL
                );
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def reserve(self, task_id: str, limit_rub: int, reservation_id: str,
                amount_rub: float) -> Reservation:
        if not isinstance(task_id, str) or not task_id.strip() or len(task_id) > 256:
            raise BudgetError("task_id_required")
        if not isinstance(reservation_id, str) or not reservation_id.strip() or len(reservation_id) > 256:
            raise BudgetError("reservation_id_required")
        limit = float(validate_limit(limit_rub))
        amount = _money(amount_rub)
        if amount <= 0:
            raise BudgetError("reservation_must_be_positive")
        now = float(self._now())
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM task_budgets WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO task_budgets(task_id,limit_rub,created_at,updated_at) VALUES(?,?,?,?)",
                    (task_id, limit, now, now),
                )
                row = db.execute("SELECT * FROM task_budgets WHERE task_id=?", (task_id,)).fetchone()
            elif row["limit_rub"] != limit:
                db.rollback()
                raise BudgetError("task_budget_limit_is_immutable")
            prior = db.execute(
                "SELECT task_id,amount_rub,state FROM budget_reservations WHERE reservation_id=?",
                (reservation_id,),
            ).fetchone()
            if prior is not None:
                db.rollback()
                raise BudgetError("reservation_id_already_used")
            available = limit - row["spent_rub"] - row["reserved_rub"]
            if row["exhausted"] or amount > available + 1e-9:
                db.rollback()
                raise BudgetExceeded("task_budget_exceeded")
            db.execute(
                "INSERT INTO budget_reservations(reservation_id,task_id,amount_rub,state,created_at) VALUES(?,?,?,?,?)",
                (reservation_id, task_id, amount, "RESERVED", now),
            )
            db.execute(
                "UPDATE task_budgets SET reserved_rub=reserved_rub+?,updated_at=? WHERE task_id=?",
                (amount, now, task_id),
            )
            db.commit()
        return Reservation(reservation_id, task_id, amount)

    def settle(self, reservation_id: str, actual_rub: float) -> BudgetSnapshot:
        actual = _money(actual_rub)
        now = float(self._now())
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            reservation = db.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id=?", (reservation_id,)
            ).fetchone()
            if reservation is None:
                db.rollback()
                raise BudgetError("reservation_not_found")
            if reservation["state"] == "SETTLED":
                if abs(reservation["actual_rub"] - actual) > 1e-9:
                    db.rollback()
                    raise BudgetError("reservation_already_settled_differently")
            elif reservation["state"] != "RESERVED":
                db.rollback()
                raise BudgetError("reservation_not_active")
            else:
                task_id = reservation["task_id"]
                db.execute(
                    "UPDATE budget_reservations SET actual_rub=?,state='SETTLED',settled_at=? WHERE reservation_id=?",
                    (actual, now, reservation_id),
                )
                db.execute(
                    """UPDATE task_budgets
                       SET reserved_rub=MAX(0,reserved_rub-?),
                           spent_rub=spent_rub+?,
                           exhausted=CASE WHEN spent_rub+? > limit_rub+0.000000001 THEN 1 ELSE exhausted END,
                           updated_at=? WHERE task_id=?""",
                    (reservation["amount_rub"], actual, actual, now, task_id),
                )
            task_id = reservation["task_id"]
            db.commit()
        return self.snapshot(task_id)

    def release(self, reservation_id: str) -> BudgetSnapshot:
        now = float(self._now())
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id=?", (reservation_id,)
            ).fetchone()
            if row is None:
                db.rollback()
                raise BudgetError("reservation_not_found")
            if row["state"] == "RESERVED":
                db.execute(
                    "UPDATE budget_reservations SET state='RELEASED',settled_at=? WHERE reservation_id=?",
                    (now, reservation_id),
                )
                db.execute(
                    "UPDATE task_budgets SET reserved_rub=MAX(0,reserved_rub-?),updated_at=? WHERE task_id=?",
                    (row["amount_rub"], now, row["task_id"]),
                )
            task_id = row["task_id"]
            db.commit()
        return self.snapshot(task_id)

    def snapshot(self, task_id: str) -> BudgetSnapshot:
        with self._connect() as db:
            row = db.execute("SELECT * FROM task_budgets WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise BudgetError("task_budget_not_found")
        remaining = max(0.0, row["limit_rub"] - row["spent_rub"] - row["reserved_rub"])
        return BudgetSnapshot(
            task_id=task_id, limit_rub=row["limit_rub"], spent_rub=row["spent_rub"],
            reserved_rub=row["reserved_rub"], remaining_rub=remaining,
            exhausted=bool(row["exhausted"]) or remaining <= 1e-9,
        )
