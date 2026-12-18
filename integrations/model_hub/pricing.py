"""UAT Model Hub — pricing primitives (fail-closed).

No prices are invented here. A price is known only when both input and output
coefficients are explicit non-negative numbers. UNKNOWN pricing => DENY for the
free route.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


class PricingError(ValueError):
    """Raised when pricing data is invalid or unknown where it must be known."""


KNOWN_CURRENCIES = frozenset({"RUB", "USD", "EUR"})


def coerce_price(value: Any) -> float | None:
    """Return a finite non-negative float, or None when unknown/invalid."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def is_known_price(input_price: Any, output_price: Any) -> bool:
    return coerce_price(input_price) is not None and coerce_price(output_price) is not None


def is_zero_price(input_price: Any, output_price: Any) -> bool:
    """True only when BOTH prices are known and exactly zero."""
    ins = coerce_price(input_price)
    outs = coerce_price(output_price)
    if ins is None or outs is None:
        return False
    return ins == 0.0 and outs == 0.0


def price_decision(
    input_price: Any,
    output_price: Any,
    *,
    currency: Any = None,
    free_route: bool = False,
) -> dict[str, Any]:
    """Fail-closed price classification.

    - unknown/None or invalid price => UNKNOWN (and DENY for free route).
    - both zero => FREE.
    - otherwise => PAID.
    """
    ins = coerce_price(input_price)
    outs = coerce_price(output_price)
    if ins is None or outs is None:
        status = "UNKNOWN"
        allowed = False
    elif ins == 0.0 and outs == 0.0:
        status = "FREE"
        allowed = True
    else:
        status = "PAID"
        allowed = not free_route
    if free_route and status in ("UNKNOWN", "PAID"):
        allowed = False
    return {
        "input_price": ins,
        "output_price": outs,
        "status": status,
        "known": ins is not None and outs is not None,
        "free": status == "FREE",
        "allowed": allowed,
        "currency": currency,
    }


def validate_currency(value: Any) -> str:
    if not isinstance(value, str) or value.strip().upper() not in KNOWN_CURRENCIES:
        raise PricingError(f"unknown currency: {value!r}")
    return value.strip().upper()