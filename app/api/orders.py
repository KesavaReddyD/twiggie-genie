"""Orders REST endpoints: preview, place, list, get, cancel (SPEC-04)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.db import get_db
from app.domain import orders as orders_service
from app.schemas import OrderOut, PlaceOrderRequest, PreviewOut

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=PreviewOut)
async def preview_order(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> PreviewOut:
    return await orders_service.preview(session, user_id)


@router.post("", response_model=OrderOut)
async def place_order(
    payload: PlaceOrderRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    return await orders_service.place(
        session,
        user_id,
        confirmation_id=payload.confirmation_id,
        acknowledge_high_value=payload.acknowledge_high_value,
    )


@router.get("", response_model=list[OrderOut])
async def list_orders(
    limit: int = Query(default=10, ge=1, le=50),
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> list[OrderOut]:
    return await orders_service.list_orders(session, user_id, limit=limit)


@router.get("/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: str,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    return await orders_service.get(session, user_id, order_id)


@router.post("/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(
    order_id: str,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> OrderOut:
    return await orders_service.cancel(session, user_id, order_id)
