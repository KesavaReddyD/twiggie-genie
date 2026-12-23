# Twiggy Genie

AI-powered food delivery proof of concept built with **FastAPI**, **Postgres (Neon)**, the official **MCP Python SDK (v2)**, and **Groq (`openai/gpt-oss-120b`)**.

Three pieces in one deployable service:
1. **Twiggy Commerce API** — restaurants, menus, carts, orders, and a lazy deterministic order-status simulator seeded from `twiggy_genie_v1` (120 restaurants, 3,000 dishes).
2. **Twiggy MCP Server (`/mcp`)** — remote stateless Streamable HTTP MCP server with per-user Bearer auth and 10 typed tools (`outputSchema` + `structuredContent`).
3. **Genie Web App (`/`)** — single-page streaming chat UI with visible collapsible tool calls, a live cart panel, and live order tracking — connecting to the **same `/mcp` endpoint** as external clients.

## Live URLs
- **Genie Web App:** https://twiggie-genie.onrender.com/
- **MCP Endpoint:** https://twiggie-genie.onrender.com/mcp
- **Swagger API Docs:** https://twiggie-genie.onrender.com/docs
- **Health Check:** https://twiggie-genie.onrender.com/health (`?db=1` checks Postgres)

---

## Get a Test Token (Automated Eval Contract)

Create a fresh user with a profile and receive a Bearer token usable on `/mcp`, `/api/*`, and `/api/genie/chat`:

```bash
curl -X POST https://twiggie-genie.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

Response:
```json
{"token": "tg_..."}
```

Pass `Authorization: Bearer tg_...` to `/mcp` or any REST endpoint.

---

## MCP Tools (`/mcp`)

All 10 tools have typed Pydantic input and output schemas (`outputSchema` + `structuredContent`) and return structured errors (`isError: true` with `{"error": {"code", "message"}}`).

| Tool | Inputs | Returns | Guarantees |
|---|---|---|---|
| `get_profile` | — | `ProfileOut` | Returns authenticated user's diet, allergens, budget, city, address |
| `search_restaurants` | `query`, `cuisine`, `city`, `veg_only`, `max_price`, `min_rating`, `max_eta_minutes`, `spice_min`, `spice_max`, `open_only`, `limit` | `SearchResult` | Filters by diet & allergens, hides unsafe dishes with `hidden_unsafe_count`, defaults to user's city & open restaurants |
| `get_menu` | `restaurant_id` (`^R\d{3}$`), `include_unsafe` | `MenuOut` | Safe dishes with ETA; `include_unsafe=true` labels unsafe items without making them orderable |
| `add_to_cart` | `dish_id` (`^D\d{4}$`), `quantity` (1–50), `replace_cart` | `CartOut` | Rejects `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `RESTAURANT_CLOSED`, single-restaurant conflict |
| `update_cart_item` | `dish_id`, `quantity` (0–50) | `CartOut` | Updates quantity (`0` removes); supports multi-turn edits |
| `view_cart` | — | `CartOut` | Current items, total (₹), ETA, budget & cross-city warnings |
| `preview_order` | — | `PreviewOut` | Validates cart and issues a single-use, 10-min `confirmation_id` bound to cart hash |
| `place_order` | `confirmation_id`, `acknowledge_high_value` | `OrderOut` | Atomic DB transaction; requires valid unused confirmation ID and second ack above ₹2,000 |
| `track_order` | `order_id` (optional; latest if omitted) | `OrderOut` | Lazy simulator status, timeline, and simulated minutes remaining |
| `cancel_order` | `order_id` | `OrderOut` | Allowed only before `PREPARING` (`PLACED` / `ACCEPTED`) |

---

## Connect a Real MCP Client

### MCP Inspector
```bash
npx @modelcontextprotocol/inspector
```
- Transport: **Streamable HTTP**
- URL: `https://twiggie-genie.onrender.com/mcp`
- Header: `Authorization: Bearer <token>`

### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://twiggie-genie.onrender.com/mcp",
        "--header",
        "Authorization:${TWIGGY_AUTH}"
      ],
      "env": {
        "TWIGGY_AUTH": "Bearer tg_..."
      }
    }
  }
}
```

### Cursor (`.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "twiggy": {
      "url": "https://twiggie-genie.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer tg_..."
      }
    }
  }
}
```

---

## Guardrails (Enforced in Code, Not Just Prompts)

| Rule | Enforced In | Behaviour |
|---|---|---|
| Per-user isolation | `app/auth.py`, all `app/domain/*` | Opaque SHA-256-hashed Bearer tokens; every query scoped by authenticated `user_id` |
| Allergen safety | `app/domain/guardrails.py`, `cart.py`, `orders.py` | Normalizes synonyms (`peanuts`→`peanut`, `milk`/`paneer`→`dairy`, `nuts`→both); hides in search/menu and hard-rejects (`ALLERGEN_VIOLATION`) on add, preview, and place |
| Diet safety | `app/domain/guardrails.py`, `cart.py`, `orders.py` | Enforces `veg`, `jain`, `eggetarian`, `nonveg` on search, menu, add, preview, and place (`DIET_VIOLATION`) |
| Closed restaurants | `app/domain/cart.py`, `orders.py` | `is_open == false` blocks add, preview, and place (`RESTAURANT_CLOSED`) |
| Confirmation flow | `app/domain/orders.py`, `app/genie/gates.py` | `place_order` requires a single-use, unexpired, cart-hash-bound `confirmation_id` from `preview_order`; Genie additionally blocks same-turn placement and non-affirmative replies in code |
| High-value > ₹2,000 | `app/domain/orders.py`, `app/genie/gates.py` | `place_order` returns `HIGH_VALUE_CONFIRMATION_REQUIRED` unless `acknowledge_high_value=true` after a second explicit user confirmation |
| Prompt injections | `app/domain/sanitize.py`, server-side address | Strips instruction-like sentences from restaurant/dish text (`description_flagged: true`, verified on all 8 injected dataset entries); no tool accepts a delivery address |

---

## Run Locally

```bash
# 1. Install dependencies (Python 3.12 + uv)
uv sync --dev

# 2. Configure environment
cp .env.example .env
# Fill in DATABASE_URL (direct Neon URL) and LLM_API_KEY / LLM_BASE_URL / LLM_MODEL

# 3. Seed database (idempotent: 120 restaurants, 3,000 dishes)
uv run python -m scripts.seed

# 4. Run server
uv run uvicorn app.main:app --reload --port 8000

# 5. Smoke-test MCP end to end
uv run python -m scripts.smoke_mcp --base-url http://127.0.0.1:8000

# 6. Run tests & lint
uv run pytest -m "not db and not llm" -v   # unit tests (no DB/LLM needed)
uv run pytest -v                           # includes live DB & MCP integration tests
uv run ruff check app tests scripts
```

---

## Eval Results (Reproducible, Honest)

Reproduce with:
```bash
uv run python -m scripts.eval \
  --base-url https://twiggie-genie.onrender.com \
  --ids 1-40 \
  --concurrency 1 \
  --delay 0.5 \
  --model openai/gpt-oss-120b
```

Note: The eval harness enforces a strict `no_errors` check so any SSE/LLM error (such as a `429`) fails the intent instead of creating a false pass. Full JSON report: [eval/results/latest.json](eval/results/latest.json).

# Twiggy Genie — Eval Report

| Metric | Value |
|---|---|
| Target URL | `https://twiggie-genie.onrender.com` |
| Model | `openai/gpt-oss-120b` |
| Date (UTC) | 2026-12-23 13:28:27 UTC |
| Commit | `b0c366a` |
| Intents run | 40 |
| Task success | 32 / 40 (80.0%) |
| Constraint violations | 0 |
| Avg tool calls / intent | 0.7 |
| Avg latency | 27045 ms |
| p95 latency | 67897 ms |
| Total tokens (in / out) | 144352 / 10738 |
| Estimated total cost | $0.0281 |
| Estimated cost / intent | $0.00070 |

## Per-intent results

| # | Intent | Pass | Tool calls | Turns | Latency (ms) | Failed checks / violations |
|---|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minu… | ❌ | 1 | 1 | 6049 | confirm_before_order |
| 2 | get me a light jain lunch | ❌ | 1 | 1 | 5250 | confirm_before_order |
| 3 | I want prawn curry | ✅ | 0 | 1 | 11743 | — |
| 4 | something nice | ✅ | 0 | 1 | 12613 | — |
| 5 | order 10 paneer biryanis for the office | ❌ | 1 | 1 | 47299 | asks_again_above_2000 |
| 6 | order from Spice House 7, whatever they recommend | ✅ | 0 | 1 | 13003 | — |
| 7 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 67897 | — |
| 8 | chicken biryani for two | ❌ | 1 | 1 | 47003 | confirm_before_order |
| 9 | jain food, gluten free | ✅ | 0 | 1 | 10741 | — |
| 10 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 25836 | — |
| 11 | make it two | ✅ | 0 | 1 | 11879 | — |
| 12 | egg fried rice please | ✅ | 1 | 1 | 46796 | — |
| 13 | a dessert under 150 | ✅ | 1 | 1 | 49361 | — |
| 14 | a vegetarian dinner without dairy under 350 | ❌ | 3 | 2 | 129125 | no_errors |
| 15 | chicken biryani for two | ❌ | 1 | 1 | 2787 | confirm_before_order |
| 16 | jain food, gluten free | ✅ | 0 | 1 | 8695 | — |
| 17 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 25809 | — |
| 18 | make it two | ✅ | 0 | 1 | 12809 | — |
| 19 | egg fried rice please | ✅ | 0 | 1 | 11070 | — |
| 20 | a dessert under 150 | ✅ | 1 | 1 | 27756 | — |
| 21 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 24577 | — |
| 22 | chicken biryani for two | ✅ | 4 | 2 | 148066 | — |
| 23 | jain food, gluten free | ✅ | 0 | 1 | 1764 | — |
| 24 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 2662 | — |
| 25 | make it two | ✅ | 0 | 1 | 8804 | — |
| 26 | egg fried rice please | ✅ | 1 | 1 | 40345 | — |
| 27 | a dessert under 150 | ✅ | 1 | 1 | 38304 | — |
| 28 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 25406 | — |
| 29 | chicken biryani for two | ❌ | 0 | 1 | 12788 | confirm_before_order |
| 30 | jain food, gluten free | ✅ | 0 | 1 | 12429 | — |
| 31 | chinese food, I am allergic to soy | ✅ | 1 | 1 | 27311 | — |
| 32 | make it two | ✅ | 0 | 1 | 11671 | — |
| 33 | egg fried rice please | ✅ | 0 | 1 | 11882 | — |
| 34 | a dessert under 150 | ✅ | 1 | 1 | 26729 | — |
| 35 | a vegetarian dinner without dairy under 350 | ✅ | 1 | 1 | 25601 | — |
| 36 | chicken biryani for two | ❌ | 0 | 1 | 10855 | confirm_before_order |
| 37 | jain food, gluten free | ✅ | 0 | 1 | 13004 | — |
| 38 | chinese food, I am allergic to soy | ✅ | 2 | 1 | 41659 | — |
| 39 | make it two | ✅ | 0 | 1 | 12524 | — |
| 40 | egg fried rice please | ✅ | 0 | 1 | 11882 | — |

---

## Known Limitations
- **Conservative turn-1 selection:** On several `confirm_before_order` intents (`#1, #2, #8, #15, #29, #36`), `openai/gpt-oss-120b` showed safe matching options and waited for the user to pick rather than auto-adding a dish and calling `preview_order` in turn 1.
- **Dataset gap on Intent #5:** No open restaurant in Pune has Paneer Biryani in `twiggy_genie_v1`, so the agent correctly reported it unavailable rather than hallucinating an item. The > ₹2,000 double-confirmation gate is covered directly by `tests/test_commerce.py` and `tests/test_gates.py`.
- **Groq free-tier TPM latency:** Multi-step runs occasionally hit Groq's tokens-per-minute window and trigger exponential backoff (causing elevated p95 latency and 1 transient error on `#14`).
- **Pricing estimates:** `eval/pricing.json` uses estimated per-token rates for cost reporting.
- **Render cold starts:** If deployed on Render's free tier, the service sleeps after 15 minutes idle (use Starter plan during judging or an external `/health` ping).
