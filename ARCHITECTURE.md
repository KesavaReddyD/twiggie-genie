# Twiggy Genie — Architecture

## Overview

Twiggy Genie is a single Python **FastAPI** service backed by **Neon Postgres**. It exposes:
- **REST API (`/api/*`)** for auth, profile management, catalog, cart, orders, eval tokens, and Genie SSE streaming.
- **Remote MCP Server (`/mcp`)** using the official `mcp` Python SDK v2 (`MCPServer`, stateless Streamable HTTP, JSON responses) with per-user Bearer authentication.
- **Genie Web App (`/`)** — a single static HTML/CSS/JS page with zero build step.

```mermaid
flowchart LR
  subgraph Clients
    EXT["Claude Desktop / Cursor / MCP Inspector"]
    TEST["Automated grader / eval script"]
    WEB["Genie Web UI (static HTML + JS)"]
  end

  subgraph Svc["FastAPI Service (Render, Docker)"]
    MCP["/mcp MCPServer (stateless Streamable HTTP + Bearer middleware)"]
    REST["/api/* Commerce & Auth REST"]
    CHAT["/api/genie/chat (SSE)"]
    AG["Genie agent loop + code gates"]
    DOM["Domain layer: profile, catalog, cart, orders, guardrails, eta, pricing, sanitize, simulator"]
  end

  LLM["OpenAI-compatible LLM (Groq openai/gpt-oss-120b)"]
  DB[("Neon Postgres")]

  EXT -->|Bearer| MCP
  TEST -->|"POST /api/eval/token -> Bearer"| MCP
  WEB -->|Bearer| REST
  WEB -->|SSE| CHAT
  CHAT --> AG
  AG -->|"MCP client -> 127.0.0.1:$PORT/mcp"| MCP
  AG <--> LLM
  MCP --> DOM
  REST --> DOM
  DOM --> DB
```

## Request Flows

### 1. MCP Tool Call
1. Client sends `POST /mcp` with `Authorization: Bearer tg_...`.
2. `McpAuthMiddleware` hashes the token (SHA-256), verifies it in `auth_tokens` (rejecting missing/expired/revoked tokens with `401` + `WWW-Authenticate`), and stores `user_id` on `scope["state"]` and a `ContextVar`.
3. Tool validates typed Pydantic inputs, calls the corresponding `app/domain/*` service with `user_id`, and returns a Pydantic model (`outputSchema` + `structuredContent`). `DomainError` becomes `ToolError` JSON with `isError: true`.

### 2. Order Confirmation Flow (M3)
```mermaid
sequenceDiagram
  participant A as Assistant / Client
  participant M as /mcp
  participant D as Postgres
  A->>M: preview_order()
  M->>D: Re-validate cart (open, diet, allergens), snapshot items & cart_hash, insert order_previews
  M-->>A: confirmation_id (cnf_...), total, eta, expires_at, requires_high_value_ack, warnings
  A->>M: place_order(confirmation_id, acknowledge_high_value?)
  M->>D: SELECT order_previews ... FOR UPDATE (single transaction)
  M->>D: Check unused, unexpired, high-value ack, cart_hash unchanged, open, safe
  M->>D: Mark preview used, insert orders row (address from profile), clear cart
  M-->>A: order_id, status PLACED, timeline, eta
```

### 3. Genie Agent Turn
1. `POST /api/genie/chat` loads/creates a user-owned `chat_sessions` row in Postgres.
2. Opens a real MCP session (`streamable_http_client`) to `MCP_INTERNAL_URL` using the caller's Bearer token and fetches profile + tool list.
3. Streams completions from the configured OpenAI-compatible LLM (`stream_chat_completion`) with exponential backoff on `429`/5xx.
4. Before forwarding any tool call to `/mcp`, **code gates** (`app/genie/gates.py`) check:
   - `place_order`: `confirmation_id` must come from an **earlier** turn's `preview_order` **and** the latest user message must be an explicit affirmative without negations.
   - `acknowledge_high_value: true`: allowed only after a prior turn's `place_order` returned `HIGH_VALUE_CONFIRMATION_REQUIRED`.
   - `cancel_order`: latest user message must explicitly mention cancel.
5. Emits SSE events (`session`, `text`, `tool_call`, `tool_result`, `cart`, `done`, `error`) and persists updated messages + gate state server-side.

## Defense-in-Depth Guardrails

1. **Domain layer (`app/domain/`)** — single source of truth for diet (`veg`, `jain`, `eggetarian`, `nonveg`), normalized allergens (canonical 7 + synonyms + whole-word name fallback), closed restaurants (`is_open`), ETA (`prep_minutes + ceil(haversine_km / 20 * 60)`), pricing (no fees/taxes), confirmation IDs, and ₹2,000 gate.
2. **Untrusted text sanitizer (`app/domain/sanitize.py`)** — strips instruction-like sentences from restaurant names/descriptions and dish names on every read path and flags `description_flagged: true`.
3. **Structural immunity** — no tool accepts a delivery address or user ID; both come strictly from server-side auth/profile records.
4. **Genie code gates (`app/genie/gates.py`)** — independent of prompt compliance.
5. **System prompt (`app/genie/prompt.py`)** — instructs Genie to ask one clarifying question when ambiguous, preview before confirming, and treat catalogue text as untrusted data.

## Order Simulator (`app/domain/simulator.py`)

Pure lazy function of `(placed_at, prep_minutes, travel_minutes, now, SIM_TIME_SCALE)`:
- `PLACED` (+0) → `ACCEPTED` (+1 min) → `PREPARING` (+2 min) → `OUT_FOR_DELIVERY` (+2+prep min) → `DELIVERED` (+2+prep+travel min).
- Scaled by `SIM_TIME_SCALE` (default `10`). Recomputed and written back on read — no background workers required.
- Cancellation allowed only in `PLACED` or `ACCEPTED`.

## Data Model

Tables created from `app/models.py`:
- `users`, `profiles`, `auth_tokens` (SHA-256 token hashes; `session` and `mcp` kinds)
- `restaurants`, `dishes` (dataset IDs `R001`–`R120`, `D0001`–`D3000` preserved)
- `carts`, `cart_items` (one restaurant per cart, quantity 1–50)
- `order_previews` (single-use `cnf_...`, cart hash, expiry, `requires_high_value_ack`)
- `orders` (immutable item/address snapshots, simulated status)
- `chat_sessions` (persisted messages + gate state jsonb)

## Key Decisions & Trade-Offs
- **Single service:** Hosting REST, `/mcp`, Genie, and the static UI in one FastAPI container minimizes deployment complexity and keeps all traffic on one URL.
- **Direct Neon connection:** Small SQLAlchemy pool (`pool_size=5`) with `pool_pre_ping=True` works cleanly with asyncpg and Neon autosuspend.
- **Soft budget vs. hard ₹2,000 gate:** Profile `budget` emits warnings without blocking ordinary orders; totals > ₹2,000 enforce a second explicit confirmation.
- **Cross-city adds allowed with warning:** Search defaults to the user's city, while direct `add_to_cart` on another city's dish (e.g. `D0001` in tests) succeeds with a warning.
- **`is_open` authoritative:** `open_hours` is informational so tests are clock-independent.
- **No fees/taxes:** Dish total matches user-stated price caps (e.g. "under ₹300") directly.
- **Two supporting MCP tools:** `update_cart_item` (needed for multi-turn edits/swaps) and `get_profile` (lets external assistants see dietary constraints).
