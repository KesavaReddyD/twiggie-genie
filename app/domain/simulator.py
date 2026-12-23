"""Pure lazy deterministic order-lifecycle simulator (SPEC-04)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

from app.models import OrderStatus

CANCELLABLE_STATUSES: frozenset[OrderStatus] = frozenset(
    {OrderStatus.PLACED, OrderStatus.ACCEPTED}
)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def timeline_offsets_minutes(
    prep_minutes: int, travel_minutes: int
) -> list[tuple[OrderStatus, int]]:
    """Return simulated minute offsets for each lifecycle milestone."""
    prep = max(0, int(prep_minutes))
    travel = max(0, int(travel_minutes))
    return [
        (OrderStatus.PLACED, 0),
        (OrderStatus.ACCEPTED, 1),
        (OrderStatus.PREPARING, 2),
        (OrderStatus.OUT_FOR_DELIVERY, 2 + prep),
        (OrderStatus.DELIVERED, 2 + prep + travel),
    ]


def timeline(
    placed_at: datetime,
    prep_minutes: int,
    travel_minutes: int,
    scale: float,
) -> list[tuple[OrderStatus, datetime]]:
    """Compute real UTC timestamps for every order status milestone."""
    base = _as_utc(placed_at)
    eff_scale = scale if scale > 0 else 1.0
    return [
        (status, base + timedelta(minutes=offset / eff_scale))
        for status, offset in timeline_offsets_minutes(prep_minutes, travel_minutes)
    ]


def status_at(
    placed_at: datetime,
    prep_minutes: int,
    travel_minutes: int,
    current_status: OrderStatus,
    now: datetime,
    scale: float,
) -> OrderStatus:
    """Return the simulated status at ``now``. CANCELLED is terminal."""
    if current_status == OrderStatus.CANCELLED:
        return OrderStatus.CANCELLED
    now_utc = _as_utc(now)
    reached = OrderStatus.PLACED
    for st, at in timeline(placed_at, prep_minutes, travel_minutes, scale):
        if now_utc >= at:
            reached = st
    return reached


def minutes_remaining(
    placed_at: datetime,
    prep_minutes: int,
    travel_minutes: int,
    current_status: OrderStatus,
    now: datetime,
    scale: float,
) -> int:
    """Return simulated minutes remaining until DELIVERED (0 if delivered or cancelled)."""
    st = status_at(placed_at, prep_minutes, travel_minutes, current_status, now, scale)
    if st in (OrderStatus.DELIVERED, OrderStatus.CANCELLED):
        return 0
    delivered_at = timeline(placed_at, prep_minutes, travel_minutes, scale)[-1][1]
    eff_scale = scale if scale > 0 else 1.0
    real_seconds_left = max(0.0, (delivered_at - _as_utc(now)).total_seconds())
    sim_minutes_left = (real_seconds_left / 60.0) * eff_scale
    return max(0, math.ceil(sim_minutes_left))


def is_cancellable(status: OrderStatus) -> bool:
    return status in CANCELLABLE_STATUSES
