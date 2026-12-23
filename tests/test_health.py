"""Smoke tests for health, error handling, and database URL normalization."""

from httpx import AsyncClient

from app.config import normalize_async_database_url
from app.domain.errors import DomainError, ErrorCode


async def test_health(client: AsyncClient) -> None:
    res = await client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


async def test_root(client: AsyncClient) -> None:
    res = await client.get("/")
    assert res.status_code == 200
    assert "Twiggy Genie" in res.text
    assert "/static/app.js" in res.text

    js = await client.get("/static/app.js")
    assert js.status_code == 200
    assert "textContent" in js.text


def test_normalize_async_database_url() -> None:
    raw = (
        "postgresql://u:p@ep-cool.ap-southeast-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    clean, connect_args = normalize_async_database_url(raw)
    assert clean == "postgresql+asyncpg://u:p@ep-cool.ap-southeast-1.aws.neon.tech/neondb"
    assert connect_args == {"ssl": "require"}


def test_domain_error_to_dict() -> None:
    err = DomainError(ErrorCode.ALLERGEN_VIOLATION, "Contains peanut")
    assert err.http_status == 422
    assert err.to_dict() == {
        "error": {"code": "ALLERGEN_VIOLATION", "message": "Contains peanut"}
    }
