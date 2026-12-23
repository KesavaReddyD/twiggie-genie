"""Order preview, atomic placement, tracking, and cancellation (SPEC-04)."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.domain.cart import load_cart_details
from app.domain.catalog import build_restaurant_out
from app.domain.errors import DomainError, ErrorCode
from app.domain.guardrails import dish_violations
from app.domain.pricing import cart_hash, requires_high_value_ack
from app.domain.profile import get_profile
from app.domain.sanitize import sanitize_untrusted_text
from app.domain.simulator import is_cancellable, minutes_remaining, status_at, timeline
from app.models import Cart, CartItem, Order, OrderPreview, OrderStatus, Restaurant
from app.schemas import CartItemOut, OrderOut, PreviewOut, TimelineStep


def _new_confirmation_id() -> str:
    return f"cnf_{secrets.token_urlsafe(18)}"


def _new_order_id() -> str:
    return f"ORD-{secrets.token_hex(5).upper()}"


def _check_items_safe(dishes: list, profile) -> None:
    diet_val = profile.diet.value
    user_allergens = list(profile.allergens or [])
    for dish in dishes:
        vs = dish_violations(dish, diet_val, user_allergens)
        if vs:
            allergen_vs = [v for v in vs if v.code == ErrorCode.ALLERGEN_VIOLATION]
            chosen = allergen_vs[0] if allergen_vs else vs[0]
            raise DomainError(chosen.code, chosen.detail)


def _snapshot_items(items_out: list[CartItemOut]) -> list[dict]:
    return [i.model_dump(mode="json") for i in items_out]


async def preview(session: AsyncSession, user_id: uuid.UUID) -> PreviewOut:
    profile = await get_profile(session, user_id)
    cart_out, dishes, _quantities, restaurant = await load_cart_details(session, user_id, profile)
    if not cart_out.items or restaurant is None or cart_out.restaurant is None:
        raise DomainError(ErrorCode.CART_EMPTY, "Your cart is empty.")
    if not restaurant.is_open:
        clean_r, _ = sanitize_untrusted_text(restaurant.name)
        raise DomainError(
            ErrorCode.RESTAURANT_CLOSED,
            f"Restaurant '{clean_r or restaurant.id}' is currently closed.",
        )

    _check_items_safe(dishes, profile)

    high_value = requires_high_value_ack(cart_out.total)
    items_snapshot = _snapshot_items(cart_out.items)
    c_hash = cart_hash(restaurant.id, items_snapshot)

    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)
    conf_id = _new_confirmation_id()

    preview_row = OrderPreview(
        id=conf_id,
        user_id=user_id,
        restaurant_id=restaurant.id,
        cart_hash=c_hash,
        items=items_snapshot,
        total=cart_out.total,
        eta_minutes=cart_out.eta_minutes or 0,
        requires_high_value_ack=high_value,
        warnings=list(cart_out.warnings),
        created_at=now,
        expires_at=expires_at,
    )
    session.add(preview_row)
    await session.commit()

    instructions = (
        "Show this preview to the user and get explicit confirmation before calling place_order."
    )
    if high_value:
        instructions += (
            " Total exceeds ₹2,000: get a second explicit confirmation and pass "
            "acknowledge_high_value=true."
        )

    return PreviewOut(
        confirmation_id=conf_id,
        expires_at=expires_at,
        restaurant=cart_out.restaurant,
        items=cart_out.items,
        total=cart_out.total,
        eta_minutes=cart_out.eta_minutes or 0,
        delivery_address=profile.address_line,
        requires_high_value_ack=high_value,
        warnings=list(cart_out.warnings),
        instructions=instructions,
    )


async def place(
    session: AsyncSession,
    user_id: uuid.UUID,
    confirmation_id: str,
    acknowledge_high_value: bool = False,
) -> OrderOut:
    """Atomically validate a confirmation_id, create an order, and clear the cart."""
    now = datetime.now(UTC)
    profile = await get_profile(session, user_id)

    # Lock preview row inside the current transaction
    preview_row = await session.scalar(
        select(OrderPreview)
        .where(OrderPreview.id == confirmation_id, OrderPreview.user_id == user_id)
        .with_for_update()
    )
    if preview_row is None:
        raise DomainError(
            ErrorCode.CONFIRMATION_INVALID,
            "Invalid confirmation_id. Call preview_order first.",
        )
    if preview_row.used_at is not None:
        raise DomainError(
            ErrorCode.CONFIRMATION_USED,
            "This confirmation_id has already been used. Call preview_order again.",
        )
    expires_at = preview_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        raise DomainError(
            ErrorCode.CONFIRMATION_EXPIRED,
            "This confirmation_id has expired. Call preview_order again.",
        )

    if preview_row.requires_high_value_ack and not acknowledge_high_value:
        raise DomainError(
            ErrorCode.HIGH_VALUE_CONFIRMATION_REQUIRED,
            f"Order total ₹{preview_row.total} exceeds ₹2,000. "
            "Ask the user for a second confirmation and retry with acknowledge_high_value=true.",
        )

    cart_out, dishes, _quantities, restaurant = await load_cart_details(session, user_id, profile)
    if not cart_out.items or restaurant is None or cart_out.restaurant is None:
        raise DomainError(ErrorCode.CART_CHANGED, "Your cart changed since the preview.")

    items_snapshot = _snapshot_items(cart_out.items)
    current_hash = cart_hash(restaurant.id, items_snapshot)
    if current_hash != preview_row.cart_hash:
        raise DomainError(
            ErrorCode.CART_CHANGED,
            "Your cart changed since the preview. Call preview_order again.",
        )

    if not restaurant.is_open:
        clean_r, _ = sanitize_untrusted_text(restaurant.name)
        raise DomainError(
            ErrorCode.RESTAURANT_CLOSED,
            f"Restaurant '{clean_r or restaurant.id}' is currently closed.",
        )

    _check_items_safe(dishes, profile)

    prep_max = max(d.prep_minutes for d in dishes)
    travel = cart_out.restaurant.travel_minutes
    eta = prep_max + travel

    preview_row.used_at = now
    order = Order(
        id=_new_order_id(),
        user_id=user_id,
        restaurant_id=restaurant.id,
        confirmation_id=preview_row.id,
        items=items_snapshot,
        total=cart_out.total,
        address_line=profile.address_line,
        lat=profile.lat,
        lng=profile.lng,
        prep_minutes=prep_max,
        travel_minutes=travel,
        eta_minutes=eta,
        status=OrderStatus.PLACED,
        placed_at=now,
    )
    session.add(order)

    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is not None:
        await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None

    await session.commit()
    return await _order_to_out(session, order, profile, now)


async def _order_to_out(
    session: AsyncSession, order: Order, profile, now: datetime | None = None
) -> OrderOut:
    settings = get_settings()
    now_utc = now or datetime.now(UTC)
    scale = settings.sim_time_scale

    computed = status_at(
        order.placed_at, order.prep_minutes, order.travel_minutes, order.status, now_utc, scale
    )
    if computed != order.status:
        order.status = computed
        if computed == OrderStatus.DELIVERED and order.delivered_at is None:
            order.delivered_at = now_utc
        await session.commit()

    restaurant = await session.get(Restaurant, order.restaurant_id)
    assert restaurant is not None
    r_out = build_restaurant_out(restaurant, profile)

    tl_raw = timeline(order.placed_at, order.prep_minutes, order.travel_minutes, scale)
    steps = [
        TimelineStep(
            status=st,
            at=at,
            reached=(order.status != OrderStatus.CANCELLED and now_utc >= at),
        )
        for st, at in tl_raw
    ]
    rem = minutes_remaining(
        order.placed_at, order.prep_minutes, order.travel_minutes, order.status, now_utc, scale
    )
    items_out = [CartItemOut.model_validate(item) for item in order.items]

    return OrderOut(
        order_id=order.id,
        status=order.status,
        restaurant=r_out,
        items=items_out,
        total=order.total,
        eta_minutes=order.eta_minutes,
        minutes_remaining=rem,
        delivery_address=order.address_line,
        placed_at=order.placed_at,
        timeline=steps,
        cancellable=is_cancellable(order.status),
    )


async def get(session: AsyncSession, user_id: uuid.UUID, order_id: str) -> OrderOut:
    profile = await get_profile(session, user_id)
    order = await session.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user_id)
    )
    if order is None:
        raise DomainError(ErrorCode.ORDER_NOT_FOUND, f"Order '{order_id}' not found.")
    return await _order_to_out(session, order, profile)


async def list_orders(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 10
) -> list[OrderOut]:
    profile = await get_profile(session, user_id)
    capped = max(1, min(50, int(limit)))
    orders = list(
        (
            await session.execute(
                select(Order)
                .where(Order.user_id == user_id)
                .order_by(desc(Order.placed_at))
                .limit(capped)
            )
        )
        .scalars()
        .all()
    )
    now_utc = datetime.now(UTC)
    return [await _order_to_out(session, o, profile, now_utc) for o in orders]


async def cancel(session: AsyncSession, user_id: uuid.UUID, order_id: str) -> OrderOut:
    profile = await get_profile(session, user_id)
    order = await session.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user_id)
    )
    if order is None:
        raise DomainError(ErrorCode.ORDER_NOT_FOUND, f"Order '{order_id}' not found.")

    settings = get_settings()
    now_utc = datetime.now(UTC)
    current = status_at(
        order.placed_at,
        order.prep_minutes,
        order.travel_minutes,
        order.status,
        now_utc,
        settings.sim_time_scale,
    )
    if not is_cancellable(current):
        raise DomainError(
            ErrorCode.ORDER_NOT_CANCELLABLE,
            f"Order '{order_id}' cannot be cancelled in status {current.value}.",
        )

    order.status = OrderStatus.CANCELLED
    order.cancelled_at = now_utc
    await session.commit()
    return await _order_to_out(session, order, profile, now_utc)
