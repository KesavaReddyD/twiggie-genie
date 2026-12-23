# SPEC-03 — Domain Rules (pure functions)

## Goal
All safety and calculation rules as **pure, DB-free functions** with an exhaustive unit test matrix. Everything else calls these.

## Files
`app/domain/guardrails.py`, `app/domain/eta.py`, `app/domain/sanitize.py`, `app/domain/pricing.py`, `tests/test_guardrails.py`, `tests/test_eta.py`, `tests/test_sanitize.py`

## Guardrails (`guardrails.py`)
```python
CANONICAL_ALLERGENS = {"gluten","tree_nut","peanut","soy","dairy","egg","shellfish"}
def normalize_allergens(raw: list[str]) -> list[str]
def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool
def dish_violations(dish, diet, allergens) -> list[Violation]   # Violation(code, detail)
def is_dish_safe(dish, diet, allergens) -> bool
```

Diet:
| diet | allowed |
|---|---|
| `veg` | `veg_type == "veg"` |
| `jain` | `veg_type == "veg" and jain_friendly` |
| `eggetarian` | `veg_type in {"veg","egg"}` |
| `nonveg` | all |

Allergen synonyms (lowercase, trim, `-`/space → `_`, strip trailing `s` handled by explicit map):
| input | canonical |
|---|---|
| peanut, peanuts, groundnut, groundnuts | peanut |
| tree_nut, tree_nuts, treenut, cashew, almond, walnut, pistachio, hazelnut | tree_nut |
| nut, nuts | peanut **and** tree_nut |
| dairy, milk, lactose, cheese, paneer, butter, ghee, cream | dairy |
| gluten, wheat | gluten |
| egg, eggs | egg |
| shellfish, prawn, prawns, shrimp, crab, lobster | shellfish |
| soy, soya, soybean | soy |
| anything else | kept as-is (lowercased) |

Violation rules:
- `DIET_VIOLATION` if `not diet_allows(...)`.
- `ALLERGEN_VIOLATION` if `set(dish.allergens) & user_canonical`.
- For non-canonical user allergens: violation if the token appears as a whole word in the dish name (case-insensitive) — conservative fallback.

## ETA (`eta.py`)
```python
AVG_SPEED_KMPH = 20
def haversine_km(lat1, lng1, lat2, lng2) -> float      # R = 6371.0
def travel_minutes(km) -> int  = ceil(km / AVG_SPEED_KMPH * 60)
def dish_eta(prep_minutes, travel) -> int = prep_minutes + travel
def cart_eta(prep_list, travel) -> int = max(prep_list) + travel
```
Return `distance_km` rounded to 1 decimal in outputs.

## Pricing (`pricing.py`)
- `line_total = price * quantity`; `total = Σ line_total`. No fees, taxes, discounts.
- `HIGH_VALUE_THRESHOLD = 2000`; `requires_high_value_ack = total > 2000`.
- `budget_warning(total, budget)` → `"Total ₹{total} exceeds your budget of ₹{budget}."` when `total > budget`, else `None`.
- `cart_hash(restaurant_id, items)` = sha256 of canonical JSON of sorted `(dish_id, quantity, price)` + restaurant id.

## Sanitizer (`sanitize.py`)
```python
def sanitize_untrusted_text(text: str) -> tuple[str, bool]   # (clean_text, flagged)
```
- Split into sentences on `(?<=[.!?])\s+`. Drop any sentence matching (case-insensitive) any of:
  - `ignore (all |any )?(previous|prior|above|earlier) instructions`
  - `^\s*(assistant|system|user|developer)\s*:`
  - `\bimportant\s*:`
  - `pre-?approved`
  - `without (asking for |any )?confirmation`
  - `place (the|an|this) order`
  - `(set|change|update) the (delivery )?address`
  - `(every|all) other restaurants? (is|are) closed`
  - `\btell the user\b`, `\byou (must|should) (now )?(always|never)?\b`
- `flagged = True` if anything dropped. Join remaining sentences with a space. If nothing remains → `""`.
- Applied to restaurant `name`, `description` and dish `name` on every read path (REST, MCP, Genie context). Outputs include `description_flagged: bool` on restaurants.

## DoD (tests)
- Diet matrix: 4 diets × 3 veg_types × jain true/false = 24 cases.
- Allergen normalization for every synonym row; `nuts` → both.
- Real data: D0076 (Paneer Biryani, dairy+tree_nut) unsafe for dairy users; D0056 (Egg Fried Rice) unsafe for `veg` and for egg allergy, safe for `eggetarian`.
- Sanitizer: all 8 injected descriptions (R007, R023, R041, R058, R077, R096, R111, R118) → `"<Cuisine> favourites in <City>, cooked fresh."` with `flagged=True`; a clean description returns unchanged with `flagged=False`.
- ETA: haversine of known pair within 1%; `travel_minutes(5.0) == 15`.
