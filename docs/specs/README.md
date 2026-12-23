# Twiggy Genie — Spec Index

Implement in order. Each spec is self-contained, lists its files, contracts and a **Definition of Done (DoD)**. A spec is complete only when its DoD passes.

| # | Spec | Rubric area |
|---|---|---|
| 00 | [Scaffold & deploy spike](00-scaffold.md) | Engineering |
| 01 | [Data model & seed](01-data-model-seed.md) | Auth & data model |
| 02 | [Auth, profile, tokens, eval token](02-auth-profile.md) | Auth & data model |
| 03 | [Domain rules (guardrails, ETA, sanitizer)](03-domain-rules.md) | Guardrails |
| 04 | [Commerce API & order simulator](04-commerce-api.md) | Commerce API |
| 05 | [MCP server](05-mcp-server.md) | MCP server |
| 06 | [Genie agent](06-genie-agent.md) | Agent quality |
| 07 | [Genie web page](07-genie-page.md) | Agent quality |
| 08 | [Evals](08-evals.md) | Evals |
| 09 | [Deploy, tests, docs](09-deploy-docs.md) | Engineering |

## Global conventions

- Python 3.12, `uv`, FastAPI, SQLAlchemy 2.0 async + asyncpg, Pydantic v2, official `mcp` SDK, `openai` SDK (OpenAI-compatible Gemini endpoint).
- **All business rules live in `app/domain/`.** REST routers (`app/api/`) and MCP tools (`app/mcp_server.py`) are thin adapters: validate input → call domain → serialize.
- Every domain function that touches user data takes `user_id: UUID` from auth as its first argument. Never accept a user id from client input.
- Errors: domain raises `DomainError(code, message, http_status)` (catalogue in SPEC-00). REST returns `{"error": {"code", "message"}}`; MCP returns `isError: true` with the same JSON as text.
- Money is integer rupees. Time is UTC `timestamptz`.
- Restaurant-sourced free text is **untrusted** and always passes through `sanitize_untrusted_text()` before leaving the domain layer.
- Dataset ids (`R001`, `D0001`) are primary keys and must never change.

## Dataset facts (verified)

- 120 restaurants (20 per city: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune), 3,000 dishes (25 per restaurant).
- Cuisines: South Indian, Chinese, Biryani, Street Food, Healthy, Desserts, North Indian, Seafood.
- Closed (`is_open=false`): R013, R026, R039, R052, R065, R078, R091, R104, R117.
- `open_hours` is `10:00-23:00` (108) or `18:00-02:00` (12); informational only.
- Injected descriptions: R007, R023, R041, R058, R077, R096, R111, R118.
- Allergen vocabulary: `gluten, tree_nut, peanut, soy, dairy, egg, shellfish`.
- `veg_type`: `veg` (2032), `nonveg` (775), `egg` (193). No `jain_friendly` dish is non-veg.
- `spice_level` is **0–5** (README says 1–5). Price ₹92–₹706. `prep_minutes` 10–30.
- Labels are internally consistent (no paneer without dairy, no prawn without shellfish, etc.).
