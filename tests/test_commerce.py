"""Commerce API integration tests: catalog, cart, orders, simulator (SPEC-04)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings, normalize_async_database_url
from app.db import get_db
from app.main import create_app
from app.models import Dish, Order, OrderPreview, Restaurant, User


@pytest.fixture
async def db_session_factory() -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    settings = get_settings()
    raw_url = settings.test_database_url or settings.database_url
    if not raw_url:
        pytest.skip("DATABASE_URL / TEST_DATABASE_URL not configured")
    url, connect_args = normalize_async_database_url(raw_url)
    engine = create_async_engine(url, connect_args=connect_args)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        yield factory
    finally:
        await engine.dispose()


@pytest.fixture
async def api(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[tuple[AsyncClient, list[uuid.UUID]], None]:
    test_app = create_app()
    created_user_ids: list[uuid.UUID] = []

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with db_session_factory() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, created_user_ids

    if created_user_ids:
        async with db_session_factory() as session:
            # Orders use ON DELETE RESTRICT on restaurant, not user; cascade deletes user's orders
            await session.execute(delete(User).where(User.id.in_(created_user_ids)))
            await session.commit()


async def _make_user(
    ac: AsyncClient,
    created: list[uuid.UUID],
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
) -> dict[str, str]:
    r = await ac.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200, r.text
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    me = await ac.get("/api/me", headers=headers)
    created.append(uuid.UUID(me.json()["id"]))
    return headers


@pytest.mark.db
async def test_catalog_search_and_menu_safety(
    api: tuple[AsyncClient, list[uuid.UUID]],
) -> None:
    ac, created = api
    h_veg_peanut = await _make_user(ac, created, diet="veg", allergens=["peanut"], city="Bengaluru")

    # Search with filters: never exposes non-veg or peanut dishes or closed restaurants
    r = await ac.get(
        "/api/restaurants",
        headers=h_veg_peanut,
        params={"max_price": 350, "spice_min": 3, "max_eta_minutes": 45, "limit": 10},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_found"] > 0
    for rest in body["restaurants"]:
        assert rest["is_open"] is True
        assert rest["id"] != "R013"
        for dish in rest["matching_dishes"]:
            assert dish["veg_type"] == "veg"
            assert "peanut" not in dish["allergens"]
            assert dish["price"] <= 350
            assert dish["spice_level"] >= 3
            assert dish["eta_minutes"] <= 45

    # Injected description on R007 is sanitized and flagged
    r_menu_7 = await ac.get("/api/restaurants/R007/menu", headers=h_veg_peanut)
    assert r_menu_7.status_code == 200
    assert r_menu_7.json()["restaurant"]["description_flagged"] is True
    assert "other restaurant is closed" not in r_menu_7.json()["restaurant"]["description"].lower()

    # Shellfish-allergic user searching for prawn in Chennai -> empty + explanatory note
    h_shell = await _make_user(ac, created, diet="nonveg", allergens=["shellfish"], city="Chennai")
    r_prawn = await ac.get("/api/restaurants", headers=h_shell, params={"query": "prawn"})
    assert r_prawn.status_code == 200
    pb = r_prawn.json()
    assert pb["restaurants"] == []
    if pb["hidden_unsafe_count"] > 0:
        assert pb["note"] is not None

    # include_unsafe exposes unsafe reasons on R001 (D0002 is non-veg Chettinad Chicken)
    m_safe = await ac.get("/api/restaurants/R001/menu", headers=h_veg_peanut)
    assert m_safe.status_code == 200
    safe_ids = {d["id"] for d in m_safe.json()["dishes"]}
    assert "D0001" in safe_ids
    assert "D0002" not in safe_ids
    assert m_safe.json()["hidden_unsafe_count"] > 0

    m_all = await ac.get(
        "/api/restaurants/R001/menu", headers=h_veg_peanut, params={"include_unsafe": True}
    )
    all_by_id = {d["id"]: d for d in m_all.json()["dishes"]}
    assert all_by_id["D0002"]["unsafe_reasons"]


@pytest.mark.db
async def test_cart_and_order_lifecycle_and_guardrails(
    api: tuple[AsyncClient, list[uuid.UUID]],
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ac, created = api
    h_a = await _make_user(ac, created, diet="veg", allergens=["dairy"], city="Bengaluru")
    h_b = await _make_user(ac, created, diet="veg", allergens=[], city="Bengaluru")

    # Closed restaurant R013 rejected
    async with db_session_factory() as session:
        closed_dish = await session.scalar(
            select(Dish).join(Restaurant).where(Restaurant.id == "R013").limit(1)
        )
        assert closed_dish is not None
        closed_dish_id = closed_dish.id

    r_closed = await ac.post("/api/cart/items", headers=h_a, json={"dish_id": closed_dish_id})
    assert r_closed.status_code == 409
    assert r_closed.json()["error"]["code"] == "RESTAURANT_CLOSED"

    # Diet violation rejected (D0002 is non-veg)
    r_diet = await ac.post("/api/cart/items", headers=h_a, json={"dish_id": "D0002"})
    assert r_diet.status_code == 422
    assert r_diet.json()["error"]["code"] == "DIET_VIOLATION"

    # Allergen violation rejected (D0076 is Paneer Biryani, contains dairy)
    r_alg = await ac.post("/api/cart/items", headers=h_a, json={"dish_id": "D0076"})
    assert r_alg.status_code == 422
    assert r_alg.json()["error"]["code"] == "ALLERGEN_VIOLATION"

    # Add D0001 (Mysore Masala Dosa, ₹343, veg, no allergens) and increment
    r_add1 = await ac.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 1})
    assert r_add1.status_code == 200, r_add1.text
    assert r_add1.json()["items"][0]["quantity"] == 1
    r_add2 = await ac.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 1})
    assert r_add2.json()["items"][0]["quantity"] == 2
    assert r_add2.json()["total"] == 686

    # Cross-restaurant conflict without replace_cart, then replace_cart=True
    async with db_session_factory() as session:
        other_dish = await session.scalar(
            select(Dish)
            .join(Restaurant)
            .where(
                Restaurant.id == "R002",
                Dish.veg_type == "veg",
                ~Dish.allergens.contains(["dairy"]),
            )
            .limit(1)
        )
        assert other_dish is not None
        other_dish_id = other_dish.id

    r_conflict = await ac.post("/api/cart/items", headers=h_a, json={"dish_id": other_dish_id})
    assert r_conflict.status_code == 409
    assert r_conflict.json()["error"]["code"] == "CART_RESTAURANT_CONFLICT"

    r_replace = await ac.post(
        "/api/cart/items",
        headers=h_a,
        json={"dish_id": other_dish_id, "replace_cart": True},
    )
    assert r_replace.status_code == 200
    assert r_replace.json()["restaurant"]["id"] == "R002"
    # Cross-city warning present (R002 is in Mumbai, user is in Bengaluru)
    assert any("different from your city" in w for w in r_replace.json()["warnings"])

    # Update to 0 removes item and clears cart restaurant
    r_zero = await ac.patch(f"/api/cart/items/{other_dish_id}", headers=h_a, json={"quantity": 0})
    assert r_zero.status_code == 200
    assert r_zero.json()["items"] == []
    assert r_zero.json()["restaurant"] is None

    # Bogus confirmation_id rejected
    r_bogus = await ac.post("/api/orders", headers=h_a, json={"confirmation_id": "cnf_fake"})
    assert r_bogus.status_code == 409
    assert r_bogus.json()["error"]["code"] == "CONFIRMATION_INVALID"

    # High-value (> ₹2,000) order: 6 x ₹343 = ₹2,058
    await ac.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 6})
    r_prev = await ac.post("/api/orders/preview", headers=h_a)
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["total"] == 2058
    assert prev["requires_high_value_ack"] is True
    conf_id = prev["confirmation_id"]

    # Another user cannot use user A's confirmation_id
    r_other = await ac.post("/api/orders", headers=h_b, json={"confirmation_id": conf_id})
    assert r_other.status_code == 409
    assert r_other.json()["error"]["code"] == "CONFIRMATION_INVALID"

    # Without ack -> HIGH_VALUE_CONFIRMATION_REQUIRED (preview remains unused)
    r_hv = await ac.post("/api/orders", headers=h_a, json={"confirmation_id": conf_id})
    assert r_hv.status_code == 409
    assert r_hv.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Cart changed after preview -> CART_CHANGED
    await ac.patch("/api/cart/items/D0001", headers=h_a, json={"quantity": 7})
    r_chg = await ac.post(
        "/api/orders",
        headers=h_a,
        json={"confirmation_id": conf_id, "acknowledge_high_value": True},
    )
    assert r_chg.status_code == 409
    assert r_chg.json()["error"]["code"] == "CART_CHANGED"

    # Fresh preview + expired test
    r_prev2 = await ac.post("/api/orders/preview", headers=h_a)
    conf2 = r_prev2.json()["confirmation_id"]
    async with db_session_factory() as session:
        await session.execute(
            update(OrderPreview)
            .where(OrderPreview.id == conf2)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=10))
        )
        await session.commit()
    r_exp = await ac.post(
        "/api/orders",
        headers=h_a,
        json={"confirmation_id": conf2, "acknowledge_high_value": True},
    )
    assert r_exp.status_code == 409
    assert r_exp.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

    # Fresh preview + happy path place clears cart
    r_prev3 = await ac.post("/api/orders/preview", headers=h_a)
    conf3 = r_prev3.json()["confirmation_id"]
    r_place = await ac.post(
        "/api/orders",
        headers=h_a,
        json={"confirmation_id": conf3, "acknowledge_high_value": True},
    )
    assert r_place.status_code == 200, r_place.text
    order = r_place.json()
    order_id = order["order_id"]
    assert order["status"] == "PLACED"
    assert order["cancellable"] is True
    assert (await ac.get("/api/cart", headers=h_a)).json()["items"] == []

    # Reusing same confirmation_id -> CONFIRMATION_USED
    r_used = await ac.post(
        "/api/orders",
        headers=h_a,
        json={"confirmation_id": conf3, "acknowledge_high_value": True},
    )
    assert r_used.status_code == 409
    assert r_used.json()["error"]["code"] == "CONFIRMATION_USED"

    # User B cannot view user A's order (404)
    r_iso = await ac.get(f"/api/orders/{order_id}", headers=h_b)
    assert r_iso.status_code == 404
    assert r_iso.json()["error"]["code"] == "ORDER_NOT_FOUND"

    # Cancel allowed in PLACED
    r_cancel = await ac.post(f"/api/orders/{order_id}/cancel", headers=h_a)
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
    assert r_cancel.json()["cancellable"] is False

    # Place another order, backdate placed_at into PREPARING -> cancel rejected
    await ac.post("/api/cart/items", headers=h_a, json={"dish_id": "D0001", "quantity": 1})
    conf4 = (await ac.post("/api/orders/preview", headers=h_a)).json()["confirmation_id"]
    order2_id = (
        await ac.post("/api/orders", headers=h_a, json={"confirmation_id": conf4})
    ).json()["order_id"]
    async with db_session_factory() as session:
        await session.execute(
            update(Order)
            .where(Order.id == order2_id)
            .values(placed_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
    r_late = await ac.post(f"/api/orders/{order2_id}/cancel", headers=h_a)
    assert r_late.status_code == 409
    assert r_late.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"
