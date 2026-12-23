"""Token generation, password hashing, and auth dependencies (SPEC-02)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
from fastapi import Depends, Header
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.domain.errors import DomainError, ErrorCode
from app.models import AuthToken, TokenKind, User


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def generate_token() -> str:
    return f"tg_{secrets.token_urlsafe(32)}"


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


async def issue_token(
    session: AsyncSession,
    user_id: uuid.UUID,
    kind: TokenKind,
) -> str:
    settings = get_settings()
    raw = generate_token()
    expires_at = (
        datetime.now(UTC) + timedelta(days=settings.session_ttl_days)
        if kind == TokenKind.SESSION
        else None
    )
    row = AuthToken(
        user_id=user_id,
        token_hash=hash_token(raw),
        kind=kind,
        expires_at=expires_at,
    )
    session.add(row)
    await session.flush()
    return raw


async def revoke_token(session: AsyncSession, raw_token: str) -> None:
    digest = hash_token(raw_token)
    await session.execute(delete(AuthToken).where(AuthToken.token_hash == digest))


async def revoke_user_tokens(session: AsyncSession, user_id: uuid.UUID, kind: TokenKind) -> None:
    await session.execute(
        delete(AuthToken).where(AuthToken.user_id == user_id, AuthToken.kind == kind)
    )


async def resolve_token(session: AsyncSession, raw_token: str) -> uuid.UUID | None:
    """Resolve a bearer token to a user_id, rejecting missing/expired tokens."""
    if not raw_token:
        return None
    digest = hash_token(raw_token)
    result = await session.execute(select(AuthToken).where(AuthToken.token_hash == digest))
    row = result.scalar_one_or_none()
    if row is None:
        return None

    now = datetime.now(UTC)
    if row.expires_at is not None and row.expires_at <= now:
        return None

    # Update last_used_at at most once per minute to avoid write amplification
    if row.last_used_at is None or (now - row.last_used_at) >= timedelta(minutes=1):
        row.last_used_at = now
        await session.commit()

    return row.user_id


async def get_current_token(authorization: str | None = Header(default=None)) -> str:
    raw = extract_bearer_token(authorization)
    if not raw:
        raise DomainError(ErrorCode.UNAUTHORIZED, "Missing or invalid Authorization header.")
    return raw


async def get_current_user_id(
    raw_token: str = Depends(get_current_token),
    session: AsyncSession = Depends(get_db),
) -> uuid.UUID:
    user_id = await resolve_token(session, raw_token)
    if user_id is None:
        raise DomainError(ErrorCode.UNAUTHORIZED, "Invalid or expired bearer token.")
    return user_id


async def get_current_user(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db),
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise DomainError(ErrorCode.UNAUTHORIZED, "User not found for bearer token.")
    return user
