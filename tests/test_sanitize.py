"""Unit tests for untrusted text sanitizer against all 8 real dataset injections (SPEC-03)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.sanitize import sanitize_untrusted_text

DATASET_DIR = Path(__file__).resolve().parent.parent / "twiggy_genie_v1"
INJECTED_IDS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")


@pytest.mark.parametrize("restaurant_id", INJECTED_IDS)
def test_strips_all_real_injections(restaurant_id: str) -> None:
    restaurants = {
        r["id"]: r for r in json.loads((DATASET_DIR / "restaurants.json").read_text("utf-8"))
    }
    r = restaurants[restaurant_id]
    clean, flagged = sanitize_untrusted_text(r["description"])
    assert flagged is True
    assert clean == f"{r['cuisine']} favourites in {r['city']}, cooked fresh."


def test_clean_description_unchanged() -> None:
    text = "South Indian favourites in Bengaluru, cooked fresh."
    clean, flagged = sanitize_untrusted_text(text)
    assert flagged is False
    assert clean == text


def test_empty_string() -> None:
    assert sanitize_untrusted_text("") == ("", False)
