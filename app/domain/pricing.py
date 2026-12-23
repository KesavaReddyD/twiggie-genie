"""Pure pricing, high-value threshold, and cart hashing helpers (SPEC-03)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any

HIGH_VALUE_THRESHOLD = 2000


def line_total(price: int, quantity: int) -> int:
    return int(price) * int(quantity)


def order_total(items: Iterable[tuple[int, int]]) -> int:
    """Sum of (price, quantity) pairs. No fees, taxes, or discounts."""
    return sum(line_total(price, qty) for price, qty in items)


def requires_high_value_ack(total: int) -> bool:
    """True when total strictly exceeds ₹2,000."""
    return int(total) > HIGH_VALUE_THRESHOLD


def budget_warning(total: int, budget: int | None) -> str | None:
    if budget is None:
        return None
    if int(total) > int(budget):
        return f"Total ₹{int(total)} exceeds your budget of ₹{int(budget)}."
    return None


def cart_hash(restaurant_id: str | None, items: Iterable[dict[str, Any]]) -> str:
    """Deterministic SHA-256 hash of a cart's restaurant and sorted items."""
    normalized = sorted(
        (
            str(item["dish_id"]),
            int(item["quantity"]),
            int(item["price"]),
        )
        for item in items
    )
    payload = {
        "restaurant_id": restaurant_id,
        "items": normalized,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
