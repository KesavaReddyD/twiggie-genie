"""Pure ETA and distance calculations (SPEC-03)."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0
AVG_SPEED_KMPH = 20.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two lat/lng points in kilometres."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def travel_minutes(km: float) -> int:
    """Estimated travel time in minutes at AVG_SPEED_KMPH, rounded up."""
    if km <= 0:
        return 0
    return math.ceil(km / AVG_SPEED_KMPH * 60)


def dish_eta(prep_minutes: int, travel: int) -> int:
    """ETA for a single dish in minutes."""
    return int(prep_minutes) + int(travel)


def cart_eta(prep_list: list[int], travel: int) -> int:
    """ETA for a cart using the longest dish preparation time."""
    if not prep_list:
        return 0
    return max(int(p) for p in prep_list) + int(travel)
