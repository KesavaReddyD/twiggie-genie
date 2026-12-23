# SPEC-01 — Data Model & Seed

## Goal
ORM models for all entities and an idempotent seed that loads the dataset unchanged.

## Files
`app/models.py`, `scripts/seed.py`, `tests/test_seed.py`

## Enums (Postgres native enums via SQLAlchemy `Enum`)
- `diet`: `veg | jain | eggetarian | nonveg`
- `veg_type`: `veg | egg | nonveg`
- `token_kind`: `session | mcp`
- `order_status`: `PLACED | ACCEPTED | PREPARING | OUT_FOR_DELIVERY | DELIVERED | CANCELLED`

## Tables
| Table | Columns | Constraints / indexes |
|---|---|---|
| `users` | `id uuid pk`, `email text null`, `password_hash text null`, `name text`, `is_eval bool default false`, `created_at timestamptz` | unique `lower(email)` (partial, where email not null) |
| `profiles` | `user_id uuid pk fk users on delete cascade`, `diet diet`, `allergens text[] default {}`, `budget int default 500`, `city text`, `address_line text`, `lat float8`, `lng float8` | check `budget > 0` |
| `auth_tokens` | `id uuid pk`, `user_id fk cascade`, `token_hash char(64) unique`, `kind token_kind`, `created_at`, `expires_at null`, `last_used_at null` | index `user_id` |
| `restaurants` | `id text pk`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating numeric(2,1)`, `open_hours text`, `is_open bool`, `price_band smallint` | index `city`, `cuisine` |
| `dishes` | `id text pk`, `restaurant_id fk`, `name`, `veg_type`, `jain_friendly bool`, `spice_level smallint`, `allergens text[]`, `price int`, `prep_minutes smallint`, `rating numeric(2,1)` | index `restaurant_id`, `price` |
| `carts` | `id uuid pk`, `user_id uuid unique fk cascade`, `restaurant_id text null fk`, `updated_at` | |
| `cart_items` | `cart_id fk cascade`, `dish_id fk`, `quantity int` | pk `(cart_id, dish_id)`, check `quantity between 1 and 50` |
| `order_previews` | `id text pk` (`cnf_` + 24 url-safe chars), `user_id fk cascade`, `restaurant_id`, `cart_hash char(64)`, `items jsonb`, `total int`, `eta_minutes int`, `requires_high_value_ack bool`, `warnings jsonb`, `created_at`, `expires_at`, `used_at null` | index `user_id` |
| `orders` | `id text pk` (`ORD-` + 10 upper alnum), `user_id fk cascade`, `restaurant_id fk`, `confirmation_id text unique`, `items jsonb`, `total int`, `address_line`, `lat`, `lng`, `prep_minutes int`, `travel_minutes int`, `eta_minutes int`, `status order_status`, `placed_at`, `cancelled_at null`, `delivered_at null` | index `(user_id, placed_at desc)` |
| `chat_sessions` | `id uuid pk`, `user_id fk cascade`, `messages jsonb default []`, `state jsonb default {}`, `created_at`, `updated_at` | index `user_id` |

`items` jsonb shape (previews & orders): `[{"dish_id","name","price","quantity","line_total","veg_type","allergens"}]` — a snapshot so later dish edits don't alter history.

## Seed (`scripts/seed.py`)
- `uv run python -m scripts.seed [--reset]`.
- `--reset`: `drop_all` then `create_all`. Without it: `create_all` (no-op for existing tables).
- Reads `twiggy_genie_v1/restaurants.json` and `dishes.json`; upserts with `INSERT … ON CONFLICT (id) DO UPDATE` in batches of 500 inside one transaction.
- Stores `description` **raw** (sanitization happens on read, SPEC-03).
- Prints counts; exits non-zero unless counts are exactly 120 / 3000.

## DoD
- Seed runs twice without error; counts stay 120 / 3000.
- `tests/test_seed.py`: R001 exists with 25 dishes; D0001 is `Mysore Masala Dosa`, ₹343, veg; R013 `is_open=false`.
