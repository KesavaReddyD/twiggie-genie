"""Cart domain service — single restaurant per cart, guardrails enforced (SPEC-04)."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.catalog import build_restaurant_out
from app.domain.errors import DomainError, ErrorCode
from app.domain.eta import cart_eta
from app.domain.guardrails import dish_violations
from app.domain.pricing import budget_warning, line_total, order_total
from app.domain.profile import get_profile
from app.domain.sanitize import sanitize_untrusted_text
from app.models import Cart, CartItem, Dish, Profile, Restaurant
from app.schemas import CartItemOut, CartOut


async def _get_or_create_cart(session: AsyncSession, user_id: uuid.UUID) -> Cart:
    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None:
        cart = Cart(user_id=user_id, restaurant_id=None)
        session.add(cart)
        await session.flush()
    return cart


def _raise_for_violations(dish_name: str, violations: list) -> None:
    if not violations:
        return
    # Prioritize ALLERGEN_VIOLATION over DIET_VIOLATION when both occur
    allergen_vs = [v for v in violations if v.code == ErrorCode.ALLERGEN_VIOLATION]
    if allergen_vs:
        raise DomainError(ErrorCode.ALLERGEN_VIOLATION, allergen_vs[0].detail)
    v = violations[0]
    raise DomainError(v.code, v.detail)


async def load_cart_details(
    session: AsyncSession, user_id: uuid.UUID, profile: Profile | None = None
) -> tuple[CartOut, list[Dish], list[int], Restaurant | None]:
    """Load cart items, dish models, and quantities; compute ETA and warnings."""
    if profile is None:
        profile = await get_profile(session, user_id)

    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None or cart.restaurant_id is None:
        empty = CartOut(restaurant=None, items=[], total=0, eta_minutes=None, warnings=[])
        return empty, [], [], None

    rows = list(
        (
            await session.execute(
                select(CartItem, Dish)
                .join(Dish, Dish.id == CartItem.dish_id)
                .where(CartItem.cart_id == cart.id)
                .order_by(Dish.id)
            )
        ).all()
    )
    if not rows:
        cart.restaurant_id = None
        await session.flush()
        empty = CartOut(restaurant=None, items=[], total=0, eta_minutes=None, warnings=[])
        return empty, [], [], None

    restaurant = await session.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        empty = CartOut(restaurant=None, items=[], total=0, eta_minutes=None, warnings=[])
        return empty, [], [], None

    r_out = build_restaurant_out(restaurant, profile)
    items_out: list[CartItemOut] = []
    dishes: list[Dish] = []
    quantities: list[int] = []
    prep_times: list[int] = []
    warnings: list[str] = []

    diet_val = profile.diet.value
    user_allergens = list(profile.allergens or [])

    for cart_item, dish in rows:
        clean_name, _ = sanitize_untrusted_text(dish.name)
        items_out.append(
            CartItemOut(
                dish_id=dish.id,
                name=clean_name or dish.id,
                price=dish.price,
                quantity=cart_item.quantity,
                line_total=line_total(dish.price, cart_item.quantity),
                veg_type=dish.veg_type,
                allergens=list(dish.allergens or []),
                spice_level=dish.spice_level,
            )
        )
        dishes.append(dish)
        quantities.append(cart_item.quantity)
        prep_times.append(dish.prep_minutes)

        vs = dish_violations(dish, diet_val, user_allergens)
        for v in vs:
            warnings.append(f"Safety warning: {v.detail}")

    total = order_total([(i.price, i.quantity) for i in items_out])
    eta = cart_eta(prep_times, r_out.travel_minutes)

    b_warn = budget_warning(total, profile.budget)
    if b_warn:
        warnings.append(b_warn)
    if not restaurant.is_open:
        warnings.append(f"Restaurant '{r_out.name}' is currently closed.")
    if restaurant.city.lower() != profile.city.lower():
        warnings.append(
            f"Restaurant '{r_out.name}' is in {restaurant.city}, "
            f"which is different from your city ({profile.city})."
        )

    cart_out = CartOut(
        restaurant=r_out,
        items=items_out,
        total=total,
        eta_minutes=eta,
        warnings=warnings,
    )
    return cart_out, dishes, quantities, restaurant


async def view(session: AsyncSession, user_id: uuid.UUID) -> CartOut:
    cart_out, _, _, _ = await load_cart_details(session, user_id)
    return cart_out


async def add_item(
    session: AsyncSession,
    user_id: uuid.UUID,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
) -> CartOut:
    if quantity < 1 or quantity > 50:
        raise DomainError(ErrorCode.QUANTITY_INVALID, "Quantity must be between 1 and 50.")

    profile = await get_profile(session, user_id)
    dish = await session.get(Dish, dish_id)
    if dish is None:
        raise DomainError(ErrorCode.DISH_NOT_FOUND, f"Dish '{dish_id}' not found.")

    restaurant = await session.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise DomainError(
            ErrorCode.RESTAURANT_NOT_FOUND, f"Restaurant '{dish.restaurant_id}' not found."
        )
    if not restaurant.is_open:
        clean_r, _ = sanitize_untrusted_text(restaurant.name)
        raise DomainError(
            ErrorCode.RESTAURANT_CLOSED,
            f"Restaurant '{clean_r or restaurant.id}' is currently closed.",
        )

    violations = dish_violations(dish, profile.diet.value, list(profile.allergens or []))
    _raise_for_violations(dish.name, violations)

    cart = await _get_or_create_cart(session, user_id)
    if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id:
        if not replace_cart:
            raise DomainError(
                ErrorCode.CART_RESTAURANT_CONFLICT,
                "Your cart has items from another restaurant. Pass replace_cart=true to switch.",
            )
        await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = restaurant.id
    elif cart.restaurant_id is None:
        cart.restaurant_id = restaurant.id

    existing = await session.get(CartItem, (cart.id, dish.id))
    if existing is not None:
        new_qty = existing.quantity + quantity
        if new_qty > 50:
            raise DomainError(
                ErrorCode.QUANTITY_INVALID, "Total quantity for a dish cannot exceed 50."
            )
        existing.quantity = new_qty
    else:
        session.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    await session.commit()
    return await view(session, user_id)


async def update_item(
    session: AsyncSession, user_id: uuid.UUID, dish_id: str, quantity: int
) -> CartOut:
    if quantity < 0 or quantity > 50:
        raise DomainError(ErrorCode.QUANTITY_INVALID, "Quantity must be between 0 and 50.")

    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None:
        raise DomainError(ErrorCode.CART_ITEM_NOT_FOUND, f"Dish '{dish_id}' is not in your cart.")

    item = await session.get(CartItem, (cart.id, dish_id))
    if item is None:
        raise DomainError(ErrorCode.CART_ITEM_NOT_FOUND, f"Dish '{dish_id}' is not in your cart.")

    if quantity == 0:
        await session.delete(item)
        await session.flush()
        remaining = await session.scalar(
            select(CartItem.dish_id).where(CartItem.cart_id == cart.id).limit(1)
        )
        if remaining is None:
            cart.restaurant_id = None
    else:
        item.quantity = quantity

    await session.commit()
    return await view(session, user_id)


async def clear(session: AsyncSession, user_id: uuid.UUID) -> CartOut:
    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is not None:
        await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None
        await session.commit()
    return CartOut(restaurant=None, items=[], total=0, eta_minutes=None, warnings=[])
