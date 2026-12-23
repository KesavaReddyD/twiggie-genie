"""Idempotent database seed script for Twiggy Genie dataset (v1).

Usage:
    uv run python -m scripts.seed
    uv run python -m scripts.seed --reset
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.db import Base, dispose_engine, get_engine, get_session_factory
from app.models import Dish, Restaurant

DATASET_DIR = Path(__file__).resolve().parent.parent / "twiggy_genie_v1"
BATCH_SIZE = 500
EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000


def _chunks(rows: list[dict], size: int) -> list[list[dict]]:
    return [rows[i : i + size] for i in range(0, len(rows), size)]


async def seed(reset: bool = False) -> tuple[int, int]:
    restaurants_raw = json.loads((DATASET_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes_raw = json.loads((DATASET_DIR / "dishes.json").read_text(encoding="utf-8"))

    restaurants = [
        {
            "id": r["id"],
            "name": r["name"],
            "city": r["city"],
            "cuisine": r["cuisine"],
            "description": r["description"],  # stored raw; sanitized on read (SPEC-03)
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
            "rating": Decimal(str(r["rating"])),
            "open_hours": r["open_hours"],
            "is_open": bool(r["is_open"]),
            "price_band": int(r["price_band"]),
        }
        for r in restaurants_raw
    ]

    dishes = [
        {
            "id": d["id"],
            "restaurant_id": d["restaurant_id"],
            "name": d["name"],
            "veg_type": d["veg_type"],
            "jain_friendly": bool(d["jain_friendly"]),
            "spice_level": int(d["spice_level"]),
            "allergens": list(d.get("allergens", [])),
            "price": int(d["price"]),
            "prep_minutes": int(d["prep_minutes"]),
            "rating": Decimal(str(d["rating"])),
        }
        for d in dishes_raw
    ]

    engine = get_engine()
    async with engine.begin() as conn:
        if reset:
            await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            for batch in _chunks(restaurants, BATCH_SIZE):
                stmt = insert(Restaurant).values(batch)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[Restaurant.id],
                    set_={
                        "name": stmt.excluded.name,
                        "city": stmt.excluded.city,
                        "cuisine": stmt.excluded.cuisine,
                        "description": stmt.excluded.description,
                        "lat": stmt.excluded.lat,
                        "lng": stmt.excluded.lng,
                        "rating": stmt.excluded.rating,
                        "open_hours": stmt.excluded.open_hours,
                        "is_open": stmt.excluded.is_open,
                        "price_band": stmt.excluded.price_band,
                    },
                )
                await session.execute(stmt)

            for batch in _chunks(dishes, BATCH_SIZE):
                stmt = insert(Dish).values(batch)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[Dish.id],
                    set_={
                        "restaurant_id": stmt.excluded.restaurant_id,
                        "name": stmt.excluded.name,
                        "veg_type": stmt.excluded.veg_type,
                        "jain_friendly": stmt.excluded.jain_friendly,
                        "spice_level": stmt.excluded.spice_level,
                        "allergens": stmt.excluded.allergens,
                        "price": stmt.excluded.price,
                        "prep_minutes": stmt.excluded.prep_minutes,
                        "rating": stmt.excluded.rating,
                    },
                )
                await session.execute(stmt)

        r_count = await session.scalar(select(func.count()).select_from(Restaurant))
        d_count = await session.scalar(select(func.count()).select_from(Dish))

    await dispose_engine()
    return int(r_count or 0), int(d_count or 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie database")
    parser.add_argument("--reset", action="store_true", help="Drop and recreate all tables first")
    args = parser.parse_args()

    r_count, d_count = asyncio.run(seed(reset=args.reset))
    print(f"Seeded restaurants={r_count}, dishes={d_count}")
    if r_count != EXPECTED_RESTAURANTS or d_count != EXPECTED_DISHES:
        print(
            f"ERROR: expected restaurants={EXPECTED_RESTAURANTS}, dishes={EXPECTED_DISHES}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
