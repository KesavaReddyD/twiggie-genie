"""Profile and MCP token endpoints (SPEC-02)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id, issue_token, revoke_user_tokens
from app.db import get_db
from app.domain.profile import get_profile, profile_to_out, update_profile
from app.models import TokenKind
from app.schemas import ProfileOut, ProfileUpdate, TokenResponse

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
async def read_profile(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> ProfileOut:
    profile = await get_profile(session, user_id)
    return profile_to_out(profile)


@router.put("", response_model=ProfileOut)
async def write_profile(
    patch: ProfileUpdate,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> ProfileOut:
    profile = await update_profile(session, user_id, patch)
    return profile_to_out(profile)


@router.post("/mcp-token", response_model=TokenResponse)
async def rotate_mcp_token(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    await revoke_user_tokens(session, user_id, TokenKind.MCP)
    token = await issue_token(session, user_id, TokenKind.MCP)
    await session.commit()
    return TokenResponse(token=token)
