"""Catalog REST endpoints: restaurant search and menu (SPEC-04)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.db import get_db
from app.domain.catalog import SearchFilters, get_menu, search
from app.schemas import MenuOut, SearchResult

router = APIRouter(prefix="/api/restaurants", tags=["catalog"])


@router.get("", response_model=SearchResult)
async def list_restaurants(
    query: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    city: str | None = Query(default=None),
    veg_only: bool = Query(default=False),
    max_price: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    spice_min: int | None = Query(default=None, ge=0, le=5),
    spice_max: int | None = Query(default=None, ge=0, le=5),
    open_only: bool = Query(default=True),
    limit: int = Query(default=10, ge=1, le=20),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> SearchResult:
    filters = SearchFilters(
        query=query,
        cuisine=cuisine,
        city=city,
        veg_only=veg_only,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        spice_min=spice_min,
        spice_max=spice_max,
        open_only=open_only,
        limit=limit,
    )
    return await search(session, user_id, filters)


@router.get("/{restaurant_id}/menu", response_model=MenuOut)
async def restaurant_menu(
    restaurant_id: str,
    include_unsafe: bool = Query(default=False),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> MenuOut:
    return await get_menu(session, user_id, restaurant_id, include_unsafe=include_unsafe)
