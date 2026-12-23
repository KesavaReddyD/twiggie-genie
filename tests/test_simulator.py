"""Unit tests for the lazy order-lifecycle simulator (SPEC-04)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.simulator import is_cancellable, minutes_remaining, status_at, timeline
from app.models import OrderStatus


def test_status_progression_scale_1() -> None:
    placed = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    prep, travel = 10, 8

    assert status_at(placed, prep, travel, OrderStatus.PLACED, placed, 1.0) == OrderStatus.PLACED
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=1), 1.0)
        == OrderStatus.ACCEPTED
    )
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=2), 1.0)
        == OrderStatus.PREPARING
    )
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=12), 1.0)
        == OrderStatus.OUT_FOR_DELIVERY
    )
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=20), 1.0)
        == OrderStatus.DELIVERED
    )
    assert (
        minutes_remaining(
            placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=20), 1.0
        )
        == 0
    )
    assert (
        minutes_remaining(
            placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=10), 1.0
        )
        == 10
    )


def test_status_progression_scale_10() -> None:
    placed = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    prep, travel = 10, 8
    tl = timeline(placed, prep, travel, 10.0)
    # DELIVERED at (2 + 10 + 8) / 10 = 2.0 real minutes
    assert tl[-1] == (OrderStatus.DELIVERED, placed + timedelta(minutes=2))
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(seconds=6), 10.0)
        == OrderStatus.ACCEPTED
    )
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(seconds=12), 10.0)
        == OrderStatus.PREPARING
    )
    assert (
        status_at(placed, prep, travel, OrderStatus.PLACED, placed + timedelta(minutes=2), 10.0)
        == OrderStatus.DELIVERED
    )


def test_cancelled_is_terminal_and_cancellable_rules() -> None:
    placed = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert (
        status_at(placed, 10, 8, OrderStatus.CANCELLED, placed + timedelta(hours=1), 1.0)
        == OrderStatus.CANCELLED
    )
    assert (
        minutes_remaining(placed, 10, 8, OrderStatus.CANCELLED, placed, 1.0) == 0
    )
    assert is_cancellable(OrderStatus.PLACED) is True
    assert is_cancellable(OrderStatus.ACCEPTED) is True
    assert is_cancellable(OrderStatus.PREPARING) is False
    assert is_cancellable(OrderStatus.OUT_FOR_DELIVERY) is False
    assert is_cancellable(OrderStatus.DELIVERED) is False
    assert is_cancellable(OrderStatus.CANCELLED) is False
