# SPEC-07 — Genie Web Page

## Goal
The brief's "Genie web app: streaming chat, visible tool calls, a live cart panel" — as **one static page** (plain HTML/CSS/JS, no build) served by FastAPI.

## Files
`app/static/index.html`, `app/static/app.js`, `app/static/styles.css`; `GET /` returns `index.html`; `/static` mounted.

## Layout
```
+-------------------------------------------------------------+
| Twiggy Genie         city · diet · allergens       [Logout] |
+--------------------------------------+----------------------+
| Chat (streaming)                     | Cart                 |
|  user / assistant bubbles            |  restaurant, items,  |
|  tool cards: ▸ add_to_cart  ✓ / ✗    |  qty, total, ETA,    |
|    (collapsed args + result JSON;    |  warnings            |
|     blocked gates shown in amber)    |----------------------|
|                                      | Orders               |
| [ message input ............ ][Send] |  id · status · ETA   |
+--------------------------------------+----------------------+
```

## Behaviour
- **Auth view** (no token in `localStorage`): tabs Login / Sign up. Sign up fields: name, email, password, city (select of 6), address line, diet (select 4), allergens (checkboxes of 7 canonical), budget. Calls SPEC-02 endpoints, stores `token`.
- **Chat**: `fetch('/api/genie/chat', {method:'POST', headers:{Authorization}, body})`, read `response.body` with a reader, parse SSE frames; append `text` deltas to the current assistant bubble; render `tool_call`/`tool_result` cards inline in order; keep `session_id` in `sessionStorage`.
- **Cart panel**: render from `cart` SSE events; also `GET /api/cart` on load.
- **Orders panel**: `GET /api/orders` on load and after `place_order`; poll every 5 s while any order is not DELIVERED/CANCELLED; cancel button when `cancellable`.
- All untrusted strings rendered with `textContent` (never `innerHTML`).
- "New chat" button clears `session_id`.

## DoD
Manual in a browser against Render: sign up → "order something spicy under 300 that arrives in 30 minutes" → tool cards stream → cart panel updates → preview shown → "yes" → order appears and progresses to DELIVERED.
