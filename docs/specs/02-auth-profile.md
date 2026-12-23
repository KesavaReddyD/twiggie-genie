# SPEC-02 — Auth, Profile, Tokens, Eval Token

## Goal
Sign up / log in, profile management, per-user opaque tokens usable as both web session and MCP bearer, and the **required** eval token contract.

## Files
`app/auth.py`, `app/schemas.py` (auth/profile models), `app/domain/profile.py`, `app/api/auth.py`, `app/api/profile.py`, `app/api/eval_token.py`, `tests/test_auth.py`

## Tokens
- Generate: `secrets.token_urlsafe(32)` prefixed `tg_` (e.g. `tg_…`). Store only `sha256(token)` hex.
- `kind=session`: from login/signup, `expires_at = now + SESSION_TTL_DAYS`.
- `kind=mcp`: from `POST /api/profile/mcp-token` and eval token endpoint, no expiry (revoked by rotation).
- Resolution (`get_current_user` dependency and MCP middleware share one function `resolve_token(raw) -> user_id | None`): `Authorization: Bearer <token>` header → hash → lookup, reject expired; update `last_used_at` at most once per minute.
- **Any valid token kind is accepted** on REST, `/mcp` and Genie.

## Passwords
`bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12))`. Password 8–128 chars. Email normalized lowercase.

## Cities
`CITY_CENTERS` (address lat/lng defaults; no geocoding):

| City | lat | lng | Aliases (case-insensitive) |
|---|---|---|---|
| Bengaluru | 12.9716 | 77.5946 | bangalore, blr |
| Mumbai | 19.0760 | 72.8777 | bombay |
| Delhi | 28.6139 | 77.2090 | new delhi |
| Hyderabad | 17.3850 | 78.4867 | |
| Chennai | 13.0827 | 80.2707 | madras |
| Pune | 18.5204 | 73.8567 | |

Unknown city → `UNKNOWN_CITY`. Profile may optionally pass explicit `lat`/`lng` (validated within ±0.5° of the city center), else center is used.

## Allergen normalization
Profile allergens are normalized with `normalize_allergens()` from SPEC-03 on every write and stored canonical (deduped, sorted).

## Endpoints
| Method & path | Auth | Body → Response |
|---|---|---|
| `POST /api/auth/signup` | none | `{email, password, name, city, address_line?, diet, allergens?: [], budget?: 500}` → `201 {token, user: Me}` |
| `POST /api/auth/login` | none | `{email, password}` → `{token, user: Me}` (`INVALID_CREDENTIALS` on any mismatch) |
| `POST /api/auth/logout` | bearer | revokes the presented token → `204` |
| `GET /api/me` | bearer | `Me = {id, email, name, profile: Profile}` |
| `GET /api/profile` | bearer | `Profile = {diet, allergens, budget, city, address_line, lat, lng}` |
| `PUT /api/profile` | bearer | partial `Profile` update → `Profile` |
| `POST /api/profile/mcp-token` | bearer | revokes previous `mcp` tokens of user, returns `{token}` (shown once) |
| **`POST /api/eval/token`** | none | see below |

### Eval token contract (required by graders)
Request: `{"diet": "veg"|"jain"|"eggetarian"|"nonveg", "allergens": [...], "city": "...", "budget": 500}`
- `diet` required (invalid → 422). Lenient defaults for the rest: `allergens` `[]`, `budget` `500`, `city` `Bengaluru` (unknown city → `UNKNOWN_CITY`).
- Creates a **fresh** user (`is_eval=true`, no email/password, `name="Eval user"`), profile (city center address `"Test address, <City>"`), and an `mcp` token.
- Response: `200 {"token": "tg_…"}` — exactly this key (extra keys allowed but not needed).
- Disabled (`EVAL_TOKEN_ENABLED=false`) → `EVAL_DISABLED`.

## Isolation
Every query on carts/orders/previews/chat_sessions filters by `user_id`. Accessing another user's order id returns `ORDER_NOT_FOUND` (never 403, to avoid leaking existence).

## DoD (tests)
- signup → login → me works; duplicate email → 409; wrong password → 401.
- eval token returns `{token}`; that token works on `GET /api/me` and its profile matches the payload (allergens normalized).
- Missing/invalid/expired/revoked bearer → 401 `UNAUTHORIZED`.
- User A cannot read user B's order (404).
