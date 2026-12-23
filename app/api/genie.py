"""Genie SSE chat API and session retrieval (SPEC-06)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_token, get_current_user_id
from app.db import get_db
from app.genie.agent import get_session_messages, run_turn

router = APIRouter(prefix="/api/genie", tags=["genie"])


class GenieChatRequest(BaseModel):
    session_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=2000)


@router.post("/chat")
async def genie_chat(
    payload: GenieChatRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
    raw_token: str = Depends(get_current_token),
    session: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    generator = run_turn(
        db=session,
        user_id=user_id,
        bearer_token=raw_token,
        user_message=payload.message,
        session_id=payload.session_id,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/sessions/{session_id}")
async def get_genie_session(
    session_id: uuid.UUID,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await get_session_messages(session, user_id, session_id)
