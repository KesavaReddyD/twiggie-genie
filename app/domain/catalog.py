"""Catalog search and menu domain services (SPEC-04)."""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.errors import DomainError, ErrorCode
from app.domain.eta import dish_eta, haversine_km, travel_minutes
from app.domain.guardrails import dish_violations
from app.domain.profile import get_profile, resolve_city
from app.domain.sanitize import sanitize_untrusted_text
from app.models import Dish, Profile, Restaurant, VegType
from app.schemas import DishOut, MenuOut, RestaurantHit, RestaurantOut, SearchResult


@dataclass
class SearchFilters:
    query: str | None = None
    cuisine: str | None = None
    city: str | None = None
    veg_only: bool = False
    max_price: int | None = None
    min_rating: float | None = None
    max_eta_minutes: int | None = None
    spice_min: int | None = None
    spice_max: int | None = None
    open_only: bool = True
    limit: int = 10


def build_restaurant_out(restaurant: Restaurant, profile: Profile) -> RestaurantOut:
    dist_km = haversine_km(profile.lat, profile.lng, restaurant.lat, restaurant.lng)
    travel = travel_minutes(dist_km)
    clean_name, name_flagged = sanitize_untrusted_text(restaurant.name)
    clean_desc, desc_flagged = sanitize_untrusted_text(restaurant.description)
    return RestaurantOut(
        id=restaurant.id,
        name=clean_name or restaurant.id,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=clean_desc,
        description_flagged=bool(name_flagged or desc_flagged),
        rating=float(restaurant.rating),
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        distance_km=round(dist_km, 1),
        travel_minutes=travel,
    )


def build_dish_out(
    dish: Dish, travel: int, unsafe_reasons: list[str] | None = None
) -> DishOut:
    clean_name, _ = sanitize_untrusted_text(dish.name)
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=clean_name or dish.id,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens or []),
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=float(dish.rating),
        eta_minutes=dish_eta(dish.prep_minutes, travel),
        unsafe_reasons=unsafe_reasons or [],
    )


def _query_matches_text(query: str, text: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    t = text.lower()
    if q in t:
        return True
    tokens = [tok for tok in q.split() if len(tok) > 1]
    return bool(tokens) and all(tok in t for tok in tokens)


def _query_matches_dish_any_token(query: str, dish_name: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    d = dish_name.lower()
    if q in d:
        return True
    tokens = [tok for tok in q.split() if len(tok) > 1]
    return any(tok in d for tok in tokens)


async def search(
    session: AsyncSession, user_id: uuid.UUID, filters: SearchFilters
) -> SearchResult:
    profile = await get_profile(session, user_id)
    target_city = profile.city
    if filters.city:
        target_city, _, _ = resolve_city(filters.city)

    limit = max(1, min(20, int(filters.limit)))

    r_stmt = select(Restaurant).where(Restaurant.city == target_city)
    if filters.open_only:
        r_stmt = r_stmt.where(Restaurant.is_open.is_(True))
    if filters.cuisine:
        r_stmt = r_stmt.where(func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower())
    if filters.min_rating is not None:
        r_stmt = r_stmt.where(Restaurant.rating >= filters.min_rating)

    restaurants = list((await session.execute(r_stmt)).scalars().all())
    if not restaurants:
        return SearchResult(
            restaurants=[],
            total_found=0,
            hidden_unsafe_count=0,
            applied_filters=_applied_filters_dict(target_city, filters),
            note="No restaurants matched your filters.",
        )

    r_ids = [r.id for r in restaurants]
    d_stmt = select(Dish).where(Dish.restaurant_id.in_(r_ids))
    if filters.veg_only:
        d_stmt = d_stmt.where(Dish.veg_type == VegType.VEG)
    if filters.max_price is not None:
        d_stmt = d_stmt.where(Dish.price <= filters.max_price)
    if filters.spice_min is not None:
        d_stmt = d_stmt.where(Dish.spice_level >= filters.spice_min)
    if filters.spice_max is not None:
        d_stmt = d_stmt.where(Dish.spice_level <= filters.spice_max)

    dishes = list((await session.execute(d_stmt)).scalars().all())
    dishes_by_r: dict[str, list[Dish]] = defaultdict(list)
    for d in dishes:
        dishes_by_r[d.restaurant_id].append(d)

    hits: list[RestaurantHit] = []
    hidden_unsafe_count = 0
    hidden_reason_counts: Counter[str] = Counter()

    query_str = (filters.query or "").strip()
    diet_val = profile.diet.value
    user_allergens = list(profile.allergens or [])

    for restaurant in restaurants:
        r_out = build_restaurant_out(restaurant, profile)
        r_matches_query = (
            not query_str
            or _query_matches_text(query_str, r_out.name)
            or _query_matches_text(query_str, restaurant.cuisine)
        )

        safe_dishes: list[DishOut] = []
        for dish in dishes_by_r.get(restaurant.id, []):
            d_eta = dish_eta(dish.prep_minutes, r_out.travel_minutes)
            if filters.max_eta_minutes is not None and d_eta > filters.max_eta_minutes:
                continue

            clean_dish_name, _ = sanitize_untrusted_text(dish.name)
            if query_str and not r_matches_query:
                if not _query_matches_dish_any_token(query_str, clean_dish_name):
                    continue

            violations = dish_violations(dish, diet_val, user_allergens)
            if violations:
                hidden_unsafe_count += 1
                for v in violations:
                    hidden_reason_counts[v.code.value] += 1
                continue

            safe_dishes.append(build_dish_out(dish, r_out.travel_minutes))

        if not safe_dishes:
            continue

        safe_dishes.sort(key=lambda d: (-d.rating, d.price, d.eta_minutes))
        hit = RestaurantHit(**r_out.model_dump(), matching_dishes=safe_dishes[:5])
        hits.append(hit)

    if filters.max_eta_minutes is not None:
        hits.sort(
            key=lambda h: (min(d.eta_minutes for d in h.matching_dishes), -h.rating, h.name)
        )
    else:
        hits.sort(key=lambda h: (-h.rating, h.name))

    total_found = len(hits)
    note: str | None = None
    if total_found == 0 and hidden_unsafe_count > 0:
        reasons_str = ", ".join(f"{k}: {v}" for k, v in sorted(hidden_reason_counts.items()))
        note = (
            f"{hidden_unsafe_count} matching dishes hidden because they conflict "
            f"with your diet/allergens ({reasons_str})."
        )

    return SearchResult(
        restaurants=hits[:limit],
        total_found=total_found,
        hidden_unsafe_count=hidden_unsafe_count,
        applied_filters=_applied_filters_dict(target_city, filters),
        note=note,
    )


def _applied_filters_dict(city: str, filters: SearchFilters) -> dict[str, Any]:
    out: dict[str, Any] = {"city": city, "open_only": filters.open_only}
    for key in (
        "query",
        "cuisine",
        "veg_only",
        "max_price",
        "min_rating",
        "max_eta_minutes",
        "spice_min",
        "spice_max",
    ):
        val = getattr(filters, key)
        if val is not None and val is not False:
            out[key] = val
    return out


async def get_menu(
    session: AsyncSession,
    user_id: uuid.UUID,
    restaurant_id: str,
    include_unsafe: bool = False,
) -> MenuOut:
    profile = await get_profile(session, user_id)
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise DomainError(
            ErrorCode.RESTAURANT_NOT_FOUND, f"Restaurant '{restaurant_id}' not found."
        )

    r_out = build_restaurant_out(restaurant, profile)
    d_stmt = select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
    dishes = list((await session.execute(d_stmt)).scalars().all())

    menu_dishes: list[DishOut] = []
    hidden_unsafe_count = 0
    hidden_reasons: Counter[str] = Counter()

    diet_val = profile.diet.value
    user_allergens = list(profile.allergens or [])

    for dish in dishes:
        violations = dish_violations(dish, diet_val, user_allergens)
        if violations:
            hidden_unsafe_count += 1
            for v in violations:
                hidden_reasons[v.code.value] += 1
            if include_unsafe:
                menu_dishes.append(
                    build_dish_out(
                        dish,
                        r_out.travel_minutes,
                        unsafe_reasons=[v.detail for v in violations],
                    )
                )
            continue
        menu_dishes.append(build_dish_out(dish, r_out.travel_minutes))

    return MenuOut(
        restaurant=r_out,
        dishes=menu_dishes,
        hidden_unsafe_count=hidden_unsafe_count,
        hidden_reasons=dict(sorted(hidden_reasons.items())),
    )
