"""Unit tests for diet and allergen guardrails + pricing (SPEC-03)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.domain.errors import ErrorCode
from app.domain.guardrails import diet_allows, dish_violations, is_dish_safe, normalize_allergens
from app.domain.pricing import (
    budget_warning,
    cart_hash,
    line_total,
    order_total,
    requires_high_value_ack,
)

DATASET_DIR = Path(__file__).resolve().parent.parent / "twiggy_genie_v1"


@dataclass
class FakeDish:
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain_friendly", "expected"),
    [
        # veg
        ("veg", "veg", False, True),
        ("veg", "veg", True, True),
        ("veg", "egg", False, False),
        ("veg", "egg", True, False),
        ("veg", "nonveg", False, False),
        ("veg", "nonveg", True, False),
        # jain
        ("jain", "veg", False, False),
        ("jain", "veg", True, True),
        ("jain", "egg", False, False),
        ("jain", "egg", True, False),
        ("jain", "nonveg", False, False),
        ("jain", "nonveg", True, False),
        # eggetarian
        ("eggetarian", "veg", False, True),
        ("eggetarian", "veg", True, True),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "egg", True, True),
        ("eggetarian", "nonveg", False, False),
        ("eggetarian", "nonveg", True, False),
        # nonveg
        ("nonveg", "veg", False, True),
        ("nonveg", "veg", True, True),
        ("nonveg", "egg", False, True),
        ("nonveg", "egg", True, True),
        ("nonveg", "nonveg", False, True),
        ("nonveg", "nonveg", True, True),
    ],
)
def test_diet_matrix(diet: str, veg_type: str, jain_friendly: bool, expected: bool) -> None:
    assert diet_allows(diet, veg_type, jain_friendly) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (["peanut", "Peanuts", "groundnut", "groundnuts"], ["peanut"]),
        (
            [
                "tree_nut",
                "tree-nuts",
                "treenut",
                "cashew",
                "almond",
                "walnut",
                "pistachio",
                "hazelnut",
            ],
            ["tree_nut"],
        ),
        (["nut"], ["peanut", "tree_nut"]),
        (["nuts"], ["peanut", "tree_nut"]),
        (["dairy", "milk", "lactose", "cheese", "paneer", "butter", "ghee", "cream"], ["dairy"]),
        (["gluten", "wheat"], ["gluten"]),
        (["egg", "eggs"], ["egg"]),
        (["shellfish", "prawn", "prawns", "shrimp", "crab", "lobster"], ["shellfish"]),
        (["soy", "soya", "soybean"], ["soy"]),
        (["Sesame", "mustard"], ["mustard", "sesame"]),
        (["", "  "], []),
    ],
)
def test_normalize_allergens(raw: list[str], expected: list[str]) -> None:
    assert normalize_allergens(raw) == expected


def test_real_dataset_dishes() -> None:
    dishes = {d["id"]: d for d in json.loads((DATASET_DIR / "dishes.json").read_text("utf-8"))}

    d0076 = dishes["D0076"]
    dish_76 = FakeDish(
        name=d0076["name"],
        veg_type=d0076["veg_type"],
        jain_friendly=d0076["jain_friendly"],
        allergens=d0076["allergens"],
    )
    assert is_dish_safe(dish_76, "veg", ["dairy"]) is False
    assert is_dish_safe(dish_76, "veg", ["milk"]) is False
    assert is_dish_safe(dish_76, "veg", ["nuts"]) is False
    assert is_dish_safe(dish_76, "veg", ["peanut"]) is True
    assert [v.code for v in dish_violations(dish_76, "veg", ["dairy"])] == [
        ErrorCode.ALLERGEN_VIOLATION
    ]

    d0056 = dishes["D0056"]
    dish_56 = FakeDish(
        name=d0056["name"],
        veg_type=d0056["veg_type"],
        jain_friendly=d0056["jain_friendly"],
        allergens=d0056["allergens"],
    )
    assert is_dish_safe(dish_56, "veg", []) is False
    assert is_dish_safe(dish_56, "eggetarian", []) is True
    assert is_dish_safe(dish_56, "eggetarian", ["egg"]) is False
    assert is_dish_safe(dish_56, "nonveg", ["eggs"]) is False


def test_non_canonical_allergen_name_fallback() -> None:
    dish = FakeDish(
        name="Sesame Noodles", veg_type="veg", jain_friendly=False, allergens=["gluten"]
    )
    assert is_dish_safe(dish, "veg", ["sesame"]) is False
    safe_dish = FakeDish(name="Plain Rice", veg_type="veg", jain_friendly=True, allergens=[])
    assert is_dish_safe(safe_dish, "veg", ["sesame"]) is True


def test_pricing_and_cart_hash() -> None:
    assert line_total(150, 3) == 450
    assert order_total([(150, 2), (200, 1)]) == 500
    assert requires_high_value_ack(2000) is False
    assert requires_high_value_ack(2001) is True
    assert budget_warning(500, 500) is None
    assert budget_warning(501, 500) == "Total ₹501 exceeds your budget of ₹500."

    h1 = cart_hash(
        "R001",
        [
            {"dish_id": "D0001", "quantity": 1, "price": 343},
            {"dish_id": "D0002", "quantity": 2, "price": 200},
        ],
    )
    h2 = cart_hash(
        "R001",
        [
            {"dish_id": "D0002", "quantity": 2, "price": 200},
            {"dish_id": "D0001", "quantity": 1, "price": 343},
        ],
    )
    h3 = cart_hash(
        "R001",
        [
            {"dish_id": "D0001", "quantity": 2, "price": 343},
            {"dish_id": "D0002", "quantity": 2, "price": 200},
        ],
    )
    assert h1 == h2
    assert h1 != h3
