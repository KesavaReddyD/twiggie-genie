"""Database seed verification tests (SPEC-01)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings, normalize_async_database_url
from app.models import Dish, Restaurant, VegType


def _get_db_url() -> str:
    settings = get_settings()
    return settings.test_database_url or settings.database_url


@pytest.mark.db
async def test_seed_counts_and_spot_checks() -> None:
    raw_url = _get_db_url()
    if not raw_url:
        pytest.skip("DATABASE_URL / TEST_DATABASE_URL not configured")

    url, connect_args = normalize_async_database_url(raw_url)
    engine = create_async_engine(url, connect_args=connect_args)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with session_factory() as session:
            r_count = await session.scalar(select(func.count()).select_from(Restaurant))
            d_count = await session.scalar(select(func.count()).select_from(Dish))
            assert r_count == 120
            assert d_count == 3000

            r001 = await session.get(Restaurant, "R001")
            assert r001 is not None
            r001_dishes = await session.scalar(
                select(func.count()).select_from(Dish).where(Dish.restaurant_id == "R001")
            )
            assert r001_dishes == 25

            d0001 = await session.get(Dish, "D0001")
            assert d0001 is not None
            assert d0001.name == "Mysore Masala Dosa"
            assert d0001.price == 343
            assert d0001.veg_type == VegType.VEG

            r013 = await session.get(Restaurant, "R013")
            assert r013 is not None
            assert r013.is_open is False
    finally:
        await engine.dispose()
