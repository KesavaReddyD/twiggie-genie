"""Unit tests for ETA and distance helpers (SPEC-03)."""

from __future__ import annotations

from app.domain.eta import cart_eta, dish_eta, haversine_km, travel_minutes


def test_haversine_known_pair() -> None:
    # Bengaluru center to Mumbai center is ~845 km
    dist = haversine_km(12.9716, 77.5946, 19.0760, 72.8777)
    assert 836 < dist < 854
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0


def test_travel_and_etas() -> None:
    assert travel_minutes(0.0) == 0
    assert travel_minutes(5.0) == 15
    assert travel_minutes(5.1) == 16  # rounded up
    assert dish_eta(12, 15) == 27
    assert cart_eta([10, 22, 15], 15) == 37
    assert cart_eta([], 15) == 0
