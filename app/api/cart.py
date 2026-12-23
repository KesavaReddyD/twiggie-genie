"""Cart REST endpoints (SPEC-04)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.db import get_db
from app.domain import cart as cart_service
from app.schemas import AddCartItemRequest, CartOut, UpdateCartItemRequest

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartOut)
async def view_cart(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> CartOut:
    return await cart_service.view(session, user_id)


@router.post("/items", response_model=CartOut)
async def add_cart_item(
    payload: AddCartItemRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> CartOut:
    return await cart_service.add_item(
        session,
        user_id,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        replace_cart=payload.replace_cart,
    )


@router.patch("/items/{dish_id}", response_model=CartOut)
async def update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> CartOut:
    return await cart_service.update_item(session, user_id, dish_id, payload.quantity)


@router.delete("", response_model=CartOut)
async def clear_cart(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> CartOut:
    return await cart_service.clear(session, user_id)
