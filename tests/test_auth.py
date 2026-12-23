"""Auth, profile, token, and eval-token tests (SPEC-02)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth import extract_bearer_token, hash_token
from app.config import get_settings, normalize_async_database_url
from app.db import get_db
from app.domain.errors import DomainError, ErrorCode
from app.domain.profile import resolve_city, validate_coords_for_city
from app.main import create_app
from app.models import AuthToken, User


def test_resolve_city_aliases_and_unknown() -> None:
    assert resolve_city("bangalore") == ("Bengaluru", 12.9716, 77.5946)
    assert resolve_city("BLR")[0] == "Bengaluru"
    assert resolve_city("bombay")[0] == "Mumbai"
    assert resolve_city("New Delhi")[0] == "Delhi"
    assert resolve_city("madras")[0] == "Chennai"
    with pytest.raises(DomainError) as exc_info:
        resolve_city("Atlantis")
    assert exc_info.value.code == ErrorCode.UNKNOWN_CITY


def test_validate_coords_for_city() -> None:
    assert validate_coords_for_city("Bengaluru", None, None) == (12.9716, 77.5946)
    assert validate_coords_for_city("Bengaluru", 13.0, 77.6) == (13.0, 77.6)
    with pytest.raises(DomainError):
        validate_coords_for_city("Bengaluru", 13.0, None)
    with pytest.raises(DomainError):
        validate_coords_for_city("Bengaluru", 19.0, 72.8)


def test_extract_bearer_token() -> None:
    assert extract_bearer_token("Bearer tg_abc") == "tg_abc"
    assert extract_bearer_token("bearer tg_abc") == "tg_abc"
    assert extract_bearer_token("Basic abc") is None
    assert extract_bearer_token(None) is None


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
async def auth_client(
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
            await session.execute(delete(User).where(User.id.in_(created_user_ids)))
            await session.commit()


@pytest.mark.db
async def test_signup_login_profile_logout_and_eval_token(
    auth_client: tuple[AsyncClient, list[uuid.UUID]],
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ac, created_user_ids = auth_client
    email = f"spec02-{uuid.uuid4().hex[:8]}@example.com"

    # Signup
    r = await ac.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "password123",
            "name": "Alice",
            "city": "bangalore",
            "diet": "veg",
            "allergens": ["Peanuts", "milk"],
            "budget": 600,
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    token = data["token"]
    user_id = uuid.UUID(data["user"]["id"])
    created_user_ids.append(user_id)
    assert token.startswith("tg_")
    assert data["user"]["profile"]["city"] == "Bengaluru"
    assert data["user"]["profile"]["allergens"] == ["dairy", "peanut"]

    # Duplicate email -> 409
    r_dup = await ac.post(
        "/api/auth/signup",
        json={
            "email": email.upper(),
            "password": "password123",
            "name": "Alice 2",
            "city": "Bengaluru",
            "diet": "veg",
        },
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "EMAIL_TAKEN"

    # Wrong password -> 401
    r_bad = await ac.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert r_bad.status_code == 401
    assert r_bad.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Good login -> 200
    r_login = await ac.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert r_login.status_code == 200
    login_token = r_login.json()["token"]
    headers = {"Authorization": f"Bearer {login_token}"}

    # GET /api/me
    r_me = await ac.get("/api/me", headers=headers)
    assert r_me.status_code == 200
    assert r_me.json()["email"] == email

    # Missing/invalid token -> 401
    assert (await ac.get("/api/me")).status_code == 401
    assert (
        await ac.get("/api/me", headers={"Authorization": "Bearer tg_invalid"})
    ).status_code == 401

    # PUT /api/profile updates allergens + city
    r_upd = await ac.put(
        "/api/profile",
        headers=headers,
        json={"city": "bombay", "allergens": ["nuts", "soya"], "budget": 450},
    )
    assert r_upd.status_code == 200
    prof = r_upd.json()
    assert prof["city"] == "Mumbai"
    assert prof["allergens"] == ["peanut", "soy", "tree_nut"]
    assert prof["budget"] == 450

    # MCP token rotation invalidates previous MCP token
    r_mcp1 = await ac.post("/api/profile/mcp-token", headers=headers)
    assert r_mcp1.status_code == 200
    mcp1 = r_mcp1.json()["token"]
    assert (await ac.get("/api/me", headers={"Authorization": f"Bearer {mcp1}"})).status_code == 200

    r_mcp2 = await ac.post("/api/profile/mcp-token", headers=headers)
    mcp2 = r_mcp2.json()["token"]
    assert (await ac.get("/api/me", headers={"Authorization": f"Bearer {mcp1}"})).status_code == 401
    assert (await ac.get("/api/me", headers={"Authorization": f"Bearer {mcp2}"})).status_code == 200

    # Expired session token -> 401
    async with db_session_factory() as session:
        await session.execute(
            update(AuthToken)
            .where(AuthToken.token_hash == hash_token(token))
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
    assert (
        await ac.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401

    # Logout revokes login_token
    r_out = await ac.post("/api/auth/logout", headers=headers)
    assert r_out.status_code == 204
    assert (await ac.get("/api/me", headers=headers)).status_code == 401

    # Eval token contract
    r_eval = await ac.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["peanuts", "wheat"], "city": "Pune", "budget": 500},
    )
    assert r_eval.status_code == 200
    eval_token = r_eval.json()["token"]
    r_eval_me = await ac.get("/api/me", headers={"Authorization": f"Bearer {eval_token}"})
    assert r_eval_me.status_code == 200
    eval_user = r_eval_me.json()
    created_user_ids.append(uuid.UUID(eval_user["id"]))
    assert eval_user["profile"]["diet"] == "jain"
    assert eval_user["profile"]["allergens"] == ["gluten", "peanut"]
    assert eval_user["profile"]["city"] == "Pune"
    assert eval_user["profile"]["budget"] == 500
