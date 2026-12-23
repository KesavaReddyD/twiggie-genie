# SPEC-04 — Commerce API & Order Simulator

## Goal
Catalog search, menus, carts, preview/place with confirmation ids, tracking, cancellation and the lifecycle simulator — as domain services exposed over REST. MCP (SPEC-05) reuses the same services and Pydantic models.

## Files
`app/domain/catalog.py`, `app/domain/cart.py`, `app/domain/orders.py`, `app/domain/simulator.py`, `app/schemas.py` (commerce models), `app/api/catalog.py`, `app/api/cart.py`, `app/api/orders.py`, `tests/test_catalog.py`, `tests/test_cart.py`, `tests/test_orders.py`, `tests/test_simulator.py`

## Shared output models (`app/schemas.py`)
- `DishOut {id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating, eta_minutes}`
- `RestaurantOut {id, name, city, cuisine, description, description_flagged, rating, price_band, is_open, open_hours, distance_km, travel_minutes}`
- `RestaurantHit = RestaurantOut + {matching_dishes: list[DishOut]}` (≤ 5, sorted by rating desc then price asc)
- `SearchResult {restaurants: list[RestaurantHit], total_found, hidden_unsafe_count, applied_filters, note?}`
- `MenuOut {restaurant: RestaurantOut, dishes: list[DishOut], hidden_unsafe_count, hidden_reasons: dict[str,int]}`
- `CartItemOut {dish_id, name, price, quantity, line_total, veg_type, allergens, spice_level}`
- `CartOut {restaurant: RestaurantOut | None, items, total, eta_minutes | None, warnings: list[str]}`
- `PreviewOut {confirmation_id, expires_at, restaurant, items, total, eta_minutes, delivery_address, requires_high_value_ack, warnings, instructions}`
- `OrderOut {order_id, status, restaurant, items, total, eta_minutes, minutes_remaining, delivery_address, placed_at, timeline: list[{status, at, reached: bool}], cancellable: bool}`

## Catalog
`search(user, filters) -> SearchResult`

| Filter | Type | Default | Semantics |
|---|---|---|---|
| `query` | str? | – | ILIKE on restaurant name, cuisine, dish name (any token match on dish name). If it matches a restaurant name/cuisine, all its safe dishes qualify. |
| `cuisine` | str? | – | case-insensitive exact |
| `city` | str? | user's city | |
| `veg_only` | bool | false | `veg_type == veg` (on top of diet rule) |
| `max_price` | int? | – | dish price ≤ |
| `min_rating` | float? | – | restaurant rating ≥ |
| `max_eta_minutes` | int? | – | dish eta ≤ |
| `spice_min` / `spice_max` | int 0–5? | – | dish spice range |
| `open_only` | bool | true | exclude `is_open=false` |
| `limit` | int 1–20 | 10 | restaurants returned |

Rules:
- A restaurant is returned only if it has ≥1 dish passing all dish filters **and** the user's diet/allergens.
- `hidden_unsafe_count` = dishes that matched the filters but were excluded by diet/allergens. If restaurants is empty and `hidden_unsafe_count > 0`, `note` = `"N matching dishes hidden because they conflict with your diet/allergens (…reasons)."`.
- Sort restaurants by: best matching dish eta asc when `max_eta_minutes` set, else rating desc.
- Implementation: load city restaurants + dishes with SQL filters for price/spice; compute ETA and safety in Python (≤ 500 rows per city — fine).

`get_menu(user, restaurant_id, include_unsafe=False) -> MenuOut` — any city; unsafe dishes excluded unless `include_unsafe` (then returned with an `unsafe_reasons` list and never orderable).

## Cart (one restaurant per cart)
- `add_item(user, dish_id, quantity=1, replace_cart=False)`:
  1. dish exists else `DISH_NOT_FOUND`; restaurant open else `RESTAURANT_CLOSED`.
  2. `dish_violations` non-empty → raise first of `ALLERGEN_VIOLATION` / `DIET_VIOLATION` with the reason in the message.
  3. Cart has another restaurant: `replace_cart` → clear then add; else `CART_RESTAURANT_CONFLICT`.
  4. Existing line → quantity **increments**; resulting quantity must be 1–50 else `QUANTITY_INVALID`.
- `update_item(user, dish_id, quantity)` — 0 removes; 1–50 sets; missing line → `CART_ITEM_NOT_FOUND`. Cart with no items → `restaurant_id = NULL`.
- `clear(user)`.
- `view(user) -> CartOut`; warnings: budget exceeded, restaurant now closed, restaurant in a different city than the user, any item now unsafe (profile changed).

## Orders
`preview(user) -> PreviewOut`
- Cart empty → `CART_EMPTY`; restaurant closed → `RESTAURANT_CLOSED`; any unsafe item → corresponding violation (blocks preview).
- Compute total, cart ETA, `cart_hash`, warnings (budget, cross-city); insert `order_previews` with `expires_at = now + CONFIRMATION_TTL_SECONDS`.
- `instructions` = "Show this preview to the user and get explicit confirmation before calling place_order." (+ "Total exceeds ₹2,000: get a second explicit confirmation and pass acknowledge_high_value=true." when applicable).

`place(user, confirmation_id, acknowledge_high_value=False) -> OrderOut` — **one transaction**:
1. `SELECT … FROM order_previews WHERE id=:id AND user_id=:uid FOR UPDATE` → none → `CONFIRMATION_INVALID`; `used_at` set → `CONFIRMATION_USED`; expired → `CONFIRMATION_EXPIRED`.
2. `requires_high_value_ack and not acknowledge_high_value` → `HIGH_VALUE_CONFIRMATION_REQUIRED` (preview stays unused so the same id can be retried with the ack).
3. Recompute current cart hash; differs → `CART_CHANGED`.
4. Re-check restaurant open and item safety (profile may have changed).
5. Mark preview used, insert order (address snapshot from profile, prep/travel/eta from preview recompute, status `PLACED`, `placed_at=now`), clear cart. Commit.
- Order placement never accepts address, price or items from input.

`get(user, order_id)`, `list(user, limit=10)` → apply simulator first.

`cancel(user, order_id)` — allowed only if current (simulated) status ∈ {PLACED, ACCEPTED}, else `ORDER_NOT_CANCELLABLE`. Sets `CANCELLED`, `cancelled_at`.

## Simulator (`simulator.py`, pure)
```python
def timeline(placed_at, prep_minutes, travel_minutes, scale) -> list[(status, at)]
# offsets in simulated minutes: ACCEPTED +1, PREPARING +2, OUT_FOR_DELIVERY +2+prep, DELIVERED +2+prep+travel
# real offset = simulated / scale
def status_at(order, now, scale) -> status   # CANCELLED is terminal and overrides
def minutes_remaining(order, now, scale) -> int  # simulated minutes to DELIVERED, 0 when delivered
```
On every read the computed status is written back if it changed (`delivered_at` set on DELIVERED).

## REST routes (all bearer-authenticated)
| Route | Domain call |
|---|---|
| `GET /api/restaurants?…filters` | `search` |
| `GET /api/restaurants/{id}/menu?include_unsafe=` | `get_menu` |
| `GET /api/cart` | `view` |
| `POST /api/cart/items {dish_id, quantity, replace_cart}` | `add_item` |
| `PATCH /api/cart/items/{dish_id} {quantity}` | `update_item` |
| `DELETE /api/cart` | `clear` |
| `POST /api/orders/preview` | `preview` |
| `POST /api/orders {confirmation_id, acknowledge_high_value}` | `place` |
| `GET /api/orders`, `GET /api/orders/{id}` | `list`, `get` |
| `POST /api/orders/{id}/cancel` | `cancel` |

## DoD (tests)
- Search: veg user never sees non-veg; peanut-allergic user never sees peanut dishes; `max_eta_minutes`, `max_price`, `min_rating`, `cuisine`, spice filters respected; closed restaurants excluded by default; "prawn" for shellfish-allergic user returns empty + note.
- Cart: unsafe add rejected (both codes); closed restaurant add rejected (R013); cross-restaurant conflict & replace; increment; update to 0 removes.
- Orders: place without/with bogus/expired/used/other-user id fails; cart change after preview → `CART_CHANGED`; > ₹2,000 requires ack then succeeds with same id; happy path clears cart.
- Simulator: status progression at offsets with scale 1 and 10; cancel allowed in PLACED, rejected in PREPARING.
