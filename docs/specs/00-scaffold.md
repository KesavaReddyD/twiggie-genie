# SPEC-00 — Scaffold & Deploy Spike

## Goal
A runnable FastAPI skeleton with config, DB session, error catalogue, tests, Docker image, and a **hello MCP tool live on Render** to de-risk the MCP mounting before feature work.

## Files
```
pyproject.toml, uv.lock, .python-version (3.12)
.env.example, .gitignore, .dockerignore, Dockerfile, render.yaml
app/__init__.py
app/main.py          # create_app(), lifespan, routers, /mcp mount, GET / and /health
app/config.py        # Settings (pydantic-settings)
app/db.py            # async engine + session dependency
app/domain/errors.py # DomainError + catalogue
app/mcp_server.py    # FastMCP instance (hello tool only in this spec)
tests/conftest.py, tests/test_health.py
```

## Dependencies
Runtime: `fastapi`, `uvicorn[standard]`, `sqlalchemy[asyncio]`, `asyncpg`, `pydantic`, `pydantic-settings`, `mcp`, `openai`, `bcrypt`, `httpx`, `sse-starlette` (or plain `StreamingResponse`).
Dev: `pytest`, `pytest-asyncio`, `ruff`.

## Config (`app/config.py`)
| Env var | Default | Notes |
|---|---|---|
| `DATABASE_URL` | required | Neon **direct** (unpooled) URL `postgresql://…?sslmode=require`. Converted internally to `postgresql+asyncpg://`; `sslmode`/`channel_binding` query params stripped and SSL passed via `connect_args={"ssl": "require"}` (asyncpg doesn't accept `sslmode`). |
| `TEST_DATABASE_URL` | optional | Neon `test` branch; used by pytest only. |
| `LLM_API_KEY` | required for Genie | Gemini API key. |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` | |
| `LLM_MODEL` | set after verifying key's models | e.g. Gemini Flash. |
| `APP_BASE_URL` | `http://localhost:8000` | Public URL (README, page). |
| `MCP_INTERNAL_URL` | `http://127.0.0.1:${PORT}/mcp` | Genie → own MCP server. |
| `SIM_TIME_SCALE` | `10` | Order simulator speed-up. |
| `EVAL_TOKEN_ENABLED` | `true` | Gates `POST /api/eval/token`. |
| `CONFIRMATION_TTL_SECONDS` | `600` | preview → place validity. |
| `SESSION_TTL_DAYS` | `7` | |
| `PORT` | `8000` | Render injects it. |

DB engine: `pool_size=5, max_overflow=5, pool_pre_ping=True` (Neon autosuspends computes).

## Error catalogue (`app/domain/errors.py`)
| Code | HTTP |
|---|---|
| `UNAUTHORIZED` | 401 |
| `INVALID_CREDENTIALS` | 401 |
| `EMAIL_TAKEN` | 409 |
| `VALIDATION_ERROR` | 422 |
| `UNKNOWN_CITY` | 422 |
| `EVAL_DISABLED` | 403 |
| `RESTAURANT_NOT_FOUND`, `DISH_NOT_FOUND`, `ORDER_NOT_FOUND`, `CART_ITEM_NOT_FOUND` | 404 |
| `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `QUANTITY_INVALID` | 422 |
| `RESTAURANT_CLOSED`, `CART_RESTAURANT_CONFLICT`, `CART_EMPTY` | 409 |
| `CONFIRMATION_INVALID`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_USED`, `CART_CHANGED` | 409 |
| `HIGH_VALUE_CONFIRMATION_REQUIRED` | 409 |
| `ORDER_NOT_CANCELLABLE` | 409 |

A FastAPI exception handler maps `DomainError` → `{"error": {"code", "message"}}` with the status; `RequestValidationError` → `VALIDATION_ERROR` 422.

## MCP mounting (must be verified in this spec)
```python
mcp = FastMCP("twiggy", stateless_http=True, json_response=True, streamable_http_path="/mcp")
mcp_app = mcp.streamable_http_app()
app = FastAPI(lifespan=lifespan)   # lifespan: async with mcp.session_manager.run(): yield
# all FastAPI routes registered first, then:
app.mount("/", McpAuthMiddleware(mcp_app))   # catch-all mount => endpoint is exactly /mcp, no 307 redirect
```
- Mounting at `/` with `streamable_http_path="/mcp"` avoids the `/mcp` → `/mcp/` redirect that some clients don't follow on POST.
- If the installed SDK enables DNS-rebinding/host checks, configure `transport_security` to allow the Render host (or disable host validation; auth is via bearer token).
- `McpAuthMiddleware` is a stub in this spec (passes through); real auth in SPEC-05.
- Hello tool: `ping() -> {"pong": true}`.

## Dockerfile
`python:3.12-slim`, copy `uv` binary from `ghcr.io/astral-sh/uv`, `uv sync --frozen --no-dev`, copy app + dataset, `CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips="*"`. Single worker.

## render.yaml (Blueprint, optional convenience)
Web service, `runtime: docker`, region `singapore`, `healthCheckPath: /health`, env vars declared with `sync: false` for secrets.

## DoD
- `uv run uvicorn app.main:app` → `GET /health` returns `{"status":"ok"}`; `GET /health?db=1` also runs `SELECT 1`.
- `uv run pytest` green; `uv run ruff check` clean.
- Deployed on Render; MCP Inspector (Streamable HTTP, `https://<host>/mcp`) lists and calls `ping`.
