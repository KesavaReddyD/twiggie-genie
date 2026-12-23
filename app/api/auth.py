"""Auth REST endpoints: signup, login, logout, me (SPEC-02)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    get_current_token,
    get_current_user,
    hash_password,
    issue_token,
    revoke_token,
    verify_password,
)
from app.db import get_db
from app.domain.errors import DomainError, ErrorCode
from app.domain.profile import create_user_with_profile, get_profile, me_to_out
from app.models import TokenKind, User
from app.schemas import AuthResponse, LoginRequest, MeOut, SignupRequest

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, session: AsyncSession = Depends(get_db)) -> AuthResponse:
    email = payload.email.strip().lower()
    if "@" not in email:
        raise DomainError(ErrorCode.VALIDATION_ERROR, "Invalid email address.")

    existing = await session.scalar(select(User.id).where(func.lower(User.email) == email))
    if existing is not None:
        raise DomainError(ErrorCode.EMAIL_TAKEN, "An account with this email already exists.")

    try:
        user, profile = await create_user_with_profile(
            session,
            name=payload.name,
            email=email,
            password_hash=hash_password(payload.password),
            city=payload.city,
            address_line=payload.address_line,
            diet=payload.diet,
            allergens=payload.allergens,
            budget=payload.budget,
            is_eval=False,
        )
        token = await issue_token(session, user.id, TokenKind.SESSION)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise DomainError(
            ErrorCode.EMAIL_TAKEN, "An account with this email already exists."
        ) from exc

    return AuthResponse(token=token, user=me_to_out(user, profile))


@router.post("/auth/login", response_model=AuthResponse)
async def login(payload: LoginRequest, session: AsyncSession = Depends(get_db)) -> AuthResponse:
    email = payload.email.strip().lower()
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.password_hash or not verify_password(
        payload.password, user.password_hash
    ):
        raise DomainError(ErrorCode.INVALID_CREDENTIALS, "Invalid email or password.")

    profile = await get_profile(session, user.id)
    token = await issue_token(session, user.id, TokenKind.SESSION)
    await session.commit()
    return AuthResponse(token=token, user=me_to_out(user, profile))


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    raw_token: str = Depends(get_current_token),
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Response:
    await revoke_token(session, raw_token)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeOut)
async def get_me(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MeOut:
    profile = await get_profile(session, user.id)
    return me_to_out(user, profile)
