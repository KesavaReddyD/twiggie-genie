"""Profile, city lookup, and user isolation domain helpers (SPEC-02)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.errors import DomainError, ErrorCode
from app.domain.guardrails import normalize_allergens
from app.models import Diet, Profile, User
from app.schemas import MeOut, ProfileOut, ProfileUpdate

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

_CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "pune": "Pune",
}


def resolve_city(raw_city: str) -> tuple[str, float, float]:
    """Normalize city name/alias and return ``(canonical_name, center_lat, center_lng)``."""
    key = (raw_city or "").strip().lower()
    canonical = _CITY_ALIASES.get(key)
    if canonical is None:
        supported = ", ".join(CITY_CENTERS.keys())
        raise DomainError(
            ErrorCode.UNKNOWN_CITY,
            f"Unknown city '{raw_city}'. Supported cities: {supported}.",
        )
    lat, lng = CITY_CENTERS[canonical]
    return canonical, lat, lng


def validate_coords_for_city(
    city: str, lat: float | None, lng: float | None
) -> tuple[float, float]:
    _, center_lat, center_lng = resolve_city(city)
    if lat is None and lng is None:
        return center_lat, center_lng
    if lat is None or lng is None:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            "Both lat and lng must be provided together.",
        )
    if abs(lat - center_lat) > 0.5 or abs(lng - center_lng) > 0.5:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR,
            f"Coordinates ({lat}, {lng}) must be within ±0.5° of {city} center.",
        )
    return float(lat), float(lng)


def profile_to_out(profile: Profile) -> ProfileOut:
    return ProfileOut(
        diet=profile.diet,
        allergens=list(profile.allergens or []),
        budget=profile.budget,
        city=profile.city,
        address_line=profile.address_line,
        lat=profile.lat,
        lng=profile.lng,
    )


def me_to_out(user: User, profile: Profile) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        name=user.name,
        profile=profile_to_out(profile),
    )


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> Profile:
    profile = await session.get(Profile, user_id)
    if profile is None:
        raise DomainError(ErrorCode.UNAUTHORIZED, "Profile not found.")
    return profile


async def update_profile(
    session: AsyncSession, user_id: uuid.UUID, patch: ProfileUpdate
) -> Profile:
    profile = await get_profile(session, user_id)

    new_city = profile.city
    if patch.city is not None:
        new_city, center_lat, center_lng = resolve_city(patch.city)
        city_changed = new_city != profile.city
        profile.city = new_city
        if city_changed and patch.lat is None and patch.lng is None:
            profile.lat = center_lat
            profile.lng = center_lng

    if patch.lat is not None or patch.lng is not None:
        lat, lng = validate_coords_for_city(new_city, patch.lat, patch.lng)
        profile.lat = lat
        profile.lng = lng

    if patch.diet is not None:
        profile.diet = patch.diet
    if patch.allergens is not None:
        profile.allergens = normalize_allergens(patch.allergens)
    if patch.budget is not None:
        profile.budget = patch.budget
    if patch.address_line is not None:
        profile.address_line = patch.address_line.strip()

    await session.commit()
    await session.refresh(profile)
    return profile


async def create_user_with_profile(
    session: AsyncSession,
    *,
    name: str,
    city: str,
    diet: Diet,
    allergens: list[str],
    budget: int = 500,
    email: str | None = None,
    password_hash: str | None = None,
    address_line: str | None = None,
    is_eval: bool = False,
) -> tuple[User, Profile]:
    canonical_city, lat, lng = resolve_city(city)
    user = User(
        email=email,
        password_hash=password_hash,
        name=name.strip(),
        is_eval=is_eval,
    )
    session.add(user)
    await session.flush()

    profile = Profile(
        user_id=user.id,
        diet=diet,
        allergens=normalize_allergens(allergens),
        budget=budget,
        city=canonical_city,
        address_line=(address_line or f"Test address, {canonical_city}").strip(),
        lat=lat,
        lng=lng,
    )
    session.add(profile)
    await session.flush()
    return user, profile
