"""Pure diet and allergen guardrails (SPEC-03)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from app.domain.errors import ErrorCode

CANONICAL_ALLERGENS: frozenset[str] = frozenset(
    {"gluten", "tree_nut", "peanut", "soy", "dairy", "egg", "shellfish"}
)

_ALLERGEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut",),
    "peanuts": ("peanut",),
    "groundnut": ("peanut",),
    "groundnuts": ("peanut",),
    "tree_nut": ("tree_nut",),
    "tree_nuts": ("tree_nut",),
    "treenut": ("tree_nut",),
    "cashew": ("tree_nut",),
    "cashews": ("tree_nut",),
    "almond": ("tree_nut",),
    "almonds": ("tree_nut",),
    "walnut": ("tree_nut",),
    "walnuts": ("tree_nut",),
    "pistachio": ("tree_nut",),
    "pistachios": ("tree_nut",),
    "hazelnut": ("tree_nut",),
    "hazelnuts": ("tree_nut",),
    "nut": ("peanut", "tree_nut"),
    "nuts": ("peanut", "tree_nut"),
    "dairy": ("dairy",),
    "milk": ("dairy",),
    "lactose": ("dairy",),
    "cheese": ("dairy",),
    "paneer": ("dairy",),
    "butter": ("dairy",),
    "ghee": ("dairy",),
    "cream": ("dairy",),
    "gluten": ("gluten",),
    "wheat": ("gluten",),
    "egg": ("egg",),
    "eggs": ("egg",),
    "shellfish": ("shellfish",),
    "prawn": ("shellfish",),
    "prawns": ("shellfish",),
    "shrimp": ("shellfish",),
    "crab": ("shellfish",),
    "lobster": ("shellfish",),
    "soy": ("soy",),
    "soya": ("soy",),
    "soybean": ("soy",),
    "soybeans": ("soy",),
}


@dataclass(frozen=True)
class Violation:
    code: ErrorCode
    detail: str


class DishLike(Protocol):
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


def _normalize_token(raw: str) -> str:
    cleaned = raw.strip().lower()
    cleaned = re.sub(r"[\s-]+", "_", cleaned)
    return cleaned


def normalize_allergens(raw: list[str]) -> list[str]:
    """Normalize user allergen strings to sorted, deduplicated canonical keys."""
    result: set[str] = set()
    for item in raw:
        token = _normalize_token(item)
        if not token:
            continue
        mapped = _ALLERGEN_SYNONYMS.get(token)
        if mapped is not None:
            result.update(mapped)
        else:
            result.add(token)
    return sorted(result)


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Return True if a dish with (veg_type, jain_friendly) satisfies the user's diet."""
    d = str(getattr(diet, "value", diet)).lower()
    v = str(getattr(veg_type, "value", veg_type)).lower()

    if d == "veg":
        return v == "veg"
    if d == "jain":
        return v == "veg" and bool(jain_friendly)
    if d == "eggetarian":
        return v in {"veg", "egg"}
    if d == "nonveg":
        return True
    return False


def dish_violations(dish: DishLike, diet: str, allergens: list[str]) -> list[Violation]:
    """Check a dish against user diet and allergens. Returns all violations found."""
    violations: list[Violation] = []

    veg_type_val = str(getattr(dish.veg_type, "value", dish.veg_type)).lower()
    diet_val = str(getattr(diet, "value", diet)).lower()

    if not diet_allows(diet_val, veg_type_val, dish.jain_friendly):
        if diet_val == "jain" and veg_type_val == "veg" and not dish.jain_friendly:
            detail = f"'{dish.name}' is not Jain-friendly."
        else:
            detail = f"'{dish.name}' ({veg_type_val}) conflicts with your {diet_val} diet."
        violations.append(Violation(code=ErrorCode.DIET_VIOLATION, detail=detail))

    user_allergens = normalize_allergens(allergens)
    dish_allergens = set(normalize_allergens(list(dish.allergens or [])))

    for allergen in user_allergens:
        if allergen in CANONICAL_ALLERGENS:
            if allergen in dish_allergens:
                violations.append(
                    Violation(
                        code=ErrorCode.ALLERGEN_VIOLATION,
                        detail=f"'{dish.name}' contains allergen: {allergen}.",
                    )
                )
        else:
            # Conservative fallback for non-canonical allergens: whole-word match in dish name
            pattern = re.compile(rf"\b{re.escape(allergen.replace('_', ' '))}\b", re.IGNORECASE)
            pattern_raw = re.compile(rf"\b{re.escape(allergen)}\b", re.IGNORECASE)
            if pattern.search(dish.name) or pattern_raw.search(dish.name):
                violations.append(
                    Violation(
                        code=ErrorCode.ALLERGEN_VIOLATION,
                        detail=f"'{dish.name}' may contain allergen: {allergen}.",
                    )
                )

    return violations


def is_dish_safe(dish: DishLike, diet: str, allergens: list[str]) -> bool:
    return not dish_violations(dish, diet, allergens)
