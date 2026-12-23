# SPEC-09 — Deploy, Tests, Docs

## Goal
Production deploy on Render + Neon, complete README and ARCHITECTURE.md, green test suite.

## Deploy
- Render web service (Docker, region Singapore, health check `/health`, auto-deploy on push to `main`). Neon project in AWS Singapore (`ap-southeast-1`) for low latency.
- Env vars on Render: `DATABASE_URL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `APP_BASE_URL`, `SIM_TIME_SCALE`, `EVAL_TOKEN_ENABLED=true`.
- Seed once from local: `uv run python -m scripts.seed` (uses `.env` `DATABASE_URL`).
- Post-deploy check: `uv run python -m scripts.smoke_mcp --base-url https://<host>`.

## Tests
`uv run pytest` — unit (domain, gates, eval checks: no DB), integration (API, MCP: `TEST_DATABASE_URL`), `-m llm` agent tests (need `LLM_API_KEY`). README lists the counts.

## README.md sections
1. What it is (3 pieces) + live URLs (`/`, `/mcp`, `/docs`).
2. **Get a test token**: `curl -X POST https://<host>/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'` → use as `Authorization: Bearer <token>` on `/mcp`.
3. MCP tools table (name, inputs, output, guarantees).
4. Connect a client: MCP Inspector, Claude Desktop (`mcp-remote`), Cursor.
5. Guardrails (what is enforced in code and where).
6. Run locally (uv, `.env`, seed, uvicorn, tests).
7. **Eval results** (`eval/results/latest.md` verbatim) + how to reproduce.
8. Known limitations (honest).

## ARCHITECTURE.md
Component diagram, request flows (MCP call, Genie turn, confirmation flow), data model, guardrail layers (domain → MCP → Genie gates → prompt), simulator design, deployment topology, key decisions and trade-offs (single service, lazy simulator, soft budget vs. hard ₹2,000, cross-city warning, `is_open` authoritative, no fees).

## DoD
- Render URL live; smoke script passes against it; README token curl works verbatim.
- `uv run pytest` green; `ruff check` clean.
