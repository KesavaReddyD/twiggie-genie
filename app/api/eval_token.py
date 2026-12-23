"""Required eval token contract endpoint: POST /api/eval/token (SPEC-02)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import issue_token
from app.config import get_settings
from app.db import get_db
from app.domain.errors import DomainError, ErrorCode
from app.domain.profile import create_user_with_profile
from app.models import TokenKind
from app.schemas import EvalTokenRequest, TokenResponse

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=TokenResponse)
async def create_eval_token(
    payload: EvalTokenRequest,
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    settings = get_settings()
    if not settings.eval_token_enabled:
        raise DomainError(ErrorCode.EVAL_DISABLED, "Eval token endpoint is disabled.")

    user, _profile = await create_user_with_profile(
        session,
        name="Eval user",
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        budget=payload.budget,
        is_eval=True,
    )
    token = await issue_token(session, user.id, TokenKind.MCP)
    await session.commit()
    return TokenResponse(token=token)
