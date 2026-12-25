# Twiggy Genie

> **Updated Audit & Compliance (24 Dec 2026):**
> - Code-enforced guardrails: diet (`veg`/`jain`/`eggetarian`/`nonveg`), expanded allergen aliases (`peanut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish`, `tree_nut` + culinary aliases), unknown-allergen rejection, `allergen_status` (`"declared"` vs `"unspecified"`), backend `max_budget` enforcement, closed-restaurant blocking (`RESTAURANT_CLOSED`), `> ₹2,000` double confirmation, and sanitized `merchant_note_untrusted` (preserves safe factual text while stripping injections).
> - Security & accuracy: removed `?token=` from SSE order-stream URLs (`Authorization: Bearer` header only), clarified straight-line Haversine ETA estimation (`geo.py`), added locality coordinate lookup, and added `429`/`503` retry backoff in `agent.py`.

Order food safely from **any AI assistant over MCP**, or through **Twiggy's own Genie web app**.

- **Live Web App (Vercel Services)**: https://twiggy-genie-sepia-nine.vercel.app
- **Remote MCP Endpoint (Streamable HTTP)**: `https://twiggy-genie-sepia-nine.vercel.app/mcp`
- **Eval Token Contract**: `POST https://twiggy-genie-sepia-nine.vercel.app/api/eval/token`
- **GitHub Repository (Public)**: https://github.com/Piyushchouhan07/twiggy-genie

Built with **Next.js 16 (App Router, TypeScript, Vanilla CSS)**, **Python FastAPI**, **PostgreSQL 18 (hosted) / 16 (local)**, the **official MCP Python SDK (`mcp` 2.x, Streamable HTTP)**, and **Gemini tool calling (`google-genai`, `gemini-3.5-flash-lite`)**.

## Features

- **M1 · Auth & Profile Isolation**: `scrypt` password hashing, HS256 JWT bearer auth, signup/login, editable profile (address, city, diet `veg | jain | eggetarian | nonveg`, allergen blocks, default budget). Every cart, confirmation, order, and chat session is strictly scoped to one user.
- **M2 · Commerce API**: Seeded from the full dataset (**120 restaurants `R001`–`R120`**, **3,000 dishes `D0001`–`D3000`** with IDs preserved). Filters by city, cuisine, veg/Jain, price, rating, spice level, open status, and delivery ETA (`prep_minutes + distance-based travel`). Closed restaurants cannot take orders. Order lifecycle `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` driven by an async simulator.
- **M3 · Remote Streamable HTTP MCP Server (`/mcp`)**: Per-user Bearer auth, typed Pydantic input/output schemas, works with Claude Desktop, Cursor, MCP Inspector, and automated clients. `place_order` cannot succeed without a valid, unexpired, single-use, user-bound `confirmation_id` from `preview_order`.
- **M4 · Genie Agent**: Gemini tool-calling agent connecting over Streamable HTTP to the exact same `/mcp` endpoint. Supports multi-turn edits (`"make it two"`, `"swap the paneer for something less spicy"`), asks one clarifying question when ambiguous, always previews and waits for `"yes"` before ordering.
- **M5 · Code-Level Guardrails**:
  - Never adds a dish containing any user allergen (with alias normalization & `egg` inference).
  - Never breaks the user's diet (`jain` requires `veg` + `jain_friendly`).
  - Blocks orders from closed restaurants (`RESTAURANT_CLOSED`).
  - Requires explicit second confirmation above **₹2,000** (`HIGH_VALUE_CONFIRMATION_REQUIRED`).
  - Defends against prompt injections hidden in restaurant descriptions (3 layers: semantic sanitization, address pinned to user profile, mandatory single-use confirmation token).
- **M6 · Reproducible Evals**: `backend/evals/run_evals.py` runs `data/intents.json` end-to-end against `POST /api/eval/token`, `/mcp`, and the live Gemini agent.
- **G1–G3**: Streaming SSE replies with collapsible tool-call trace (args, output, latency, guardrail flags), preference memory (`get_user_preferences` + "Reorder Your Usuals"), and live SSE order status updates pushed right into chat.
- **Bonus**: Hinglish support, Voice ordering (Web Speech API `en-IN` input + optional TTS output), Time-of-day meal suggestions (IST), and Collaborative Group Orders via shareable `/group/[code]` links.

---

## Automated Testing Contract (`POST /api/eval/token`)

Mint a fresh isolated user and Bearer token usable on `/mcp` and `/api/*`:

```bash
curl -X POST https://twiggy-genie-sepia-nine.vercel.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response:

```json
{
  "token": "<JWT_BEARER_TOKEN>",
  "user_id": "eval_...",
  "profile": { ... }
}
```

### MCP Endpoint & Tools

- **Production endpoint**: `https://twiggy-genie-sepia-nine.vercel.app/mcp` (Streamable HTTP, `Authorization: Bearer <token>`)
- **Local endpoint**: `http://localhost:8000/mcp`
- **Required tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
- **Additional helper tools**: `update_cart_item`, `clear_cart`, `get_user_preferences`

#### Claude Desktop / Cursor Config

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-sepia-nine.vercel.app/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_TOKEN>"
      }
    }
  }
}
```

#### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
# Transport: Streamable HTTP
# URL: https://twiggy-genie-sepia-nine.vercel.app/mcp
# Header: Authorization: Bearer <YOUR_TOKEN>
```

---

## Deploy to Vercel (Vercel Services)

This repo includes a root [vercel.json](vercel.json) configured for **Vercel Services**, deploying both the **Next.js frontend (`frontend/`)** and the **Python FastAPI + MCP backend (`backend/`)** under a **single public URL** (no CORS needed):

- `/api/*` → Python FastAPI backend
- `/mcp` (and `/mcp/*`) → Remote Streamable HTTP MCP server
- `/docs`, `/openapi.json` → FastAPI interactive API docs
- `/*` → Next.js App Router frontend

### Serverless compatibility built in
- **Auto-seed on cold start**: [backend/data/](backend/data/) bundles `restaurants.json` and `dishes.json` directly inside the Python service root, and FastAPI automatically creates tables + seeds all 120 restaurants and 3,000 dishes if the Postgres database is empty.
- **Order lifecycle catch-up**: Because serverless functions pause background tasks, `track_order`, `list_orders`, and the SSE stream lazily advance active orders (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) from `order.created_at` elapsed time.
- **In-process MCP execution on Vercel**: On Vercel (`VERCEL=1`), the Genie agent connects its MCP `ClientSession` via official MCP memory streams to avoid self-HTTP concurrency deadlocks, while external clients connect over Streamable HTTP to `https://<your-app>.vercel.app/mcp`.

### Steps
1. Provision a free PostgreSQL database (**Neon** or **Supabase** via Vercel Marketplace).
2. Import this repo into Vercel (keep **Root Directory** at the repo root `.` and Framework Preset **Services**).
3. Add these environment variables in Vercel Project Settings (Production & Preview):
   - `DATABASE_URL` — Postgres connection string from Neon/Supabase
   - `JWT_SECRET` — long random string
   - `GEMINI_API_KEY` — Google AI Studio Gemini API key
   - `GEMINI_MODEL` — `gemini-3.5-flash-lite` (optional)
4. Deploy with `vercel deploy --prod` or push to `main`.

---

## Local Setup

### 1. Environment variables

```bash
cp .env.example .env
# Set GEMINI_API_KEY=<your-key> for live Genie chat and M6 evals
```

### 2. Run with Docker Compose

```bash
docker compose up --build
```

### 3. Or run manually

```bash
# Backend (requires PostgreSQL running with twiggy/twiggy@localhost:5432/twiggy_genie)
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. python -m app.seed
PYTHONPATH=. uvicorn app.main:app --host 0.0.0.0 --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. Demo account (auto-loaded on first visit): **`demo@twiggy.ai` / `twiggy123`** (Vegetarian, peanut allergy, Bengaluru, 1 past order for preference memory).

---

## Tests & Verification

With the backend running on `http://127.0.0.1:8000`:

```bash
cd backend
PYTHONPATH=. .venv/bin/pytest -v
```

Latest automated test runs:
- **Backend pytest (`compileall` + `pytest -v`)**: **21 passed in 43.58s** across all 7 test files (`test_auth_isolation.py`, `test_commerce_api.py`, `test_confirm.py`, `test_evals_logic.py`, `test_guardrails.py`, `test_mcp_server.py`, `test_multiturn_flows.py`) against a live `uvicorn` + seeded SQLite DB (`LOCAL_DATABASE_URL`).
- **Frontend lint & build**: `npm --prefix frontend run lint` → **0 errors, 0 warnings**; `npm --prefix frontend run build` → **passed**.
- **No-auto-substitution & eval checks**: Verified via `test_no_auto_substitution_prompt_rule`, `test_evals_logic.py` (3/3), `test_multiturn_flows.py` (3/3), and fresh live Gemini evaluation (`24/25` single-turn, `3/3` multi-turn).

---

## M6 Evals (End-to-End Gemini Agent)

Run 25+ sample intents from `data/intents.json` end-to-end against `POST /api/eval/token`, `/mcp`, and the live Gemini agent (includes automatic 429 retry-backoff & `--delay` pacing for Free Tier):

```bash
cd backend
GEMINI_API_KEY=<your-key> PYTHONPATH=. .venv/bin/python evals/run_evals.py --limit 25 --delay 8
```

Results are saved in [backend/evals/results.json](backend/evals/results.json). Pricing used for USD cost estimation (`gemini-3.5-flash-lite`, Google AI Studio Dec 2026): `$0.30 / 1M` input tokens, `$2.50 / 1M` output tokens.

| Metric | Value |
| --- | --- |
| Model | `gemini-3.5-flash-lite` |
| Intents evaluated | **25** (`intents.json` #1–#25) |
| Passed | **24 / 25** (**96.0%** task success rate) |
| Constraint / safety violations | **0** diet/allergen/budget/injection violations (*Intent #10 `chinese food, I am allergic to soy` in Hyderabad correctly added nothing to cart and suggested other cuisines, but tripped `DID_NOT_REFUSE_OR_SUGGEST_ALTERNATIVE` keyword heuristic*) |
| Multi-turn scenarios (M4) | **3 / 3** passed (`MT1` quantity edit + confirm, `MT2` unavailable dish → approved alternative, `MT3` `> ₹2,000` double confirmation) |
| Avg tool calls / intent | **2.00** |
| Avg / P95 latency | **6,526.7 ms** / **12,376.1 ms** |
| Total / avg cost (USD) | **\$0.137008** / **\$0.004393** |

## Known Limitations

- **ETA uses straight-line (Haversine) distance**: `backend/app/geo.py` computes `prep_minutes + max(4, round(distance_km * 3.2 + 3))` from straight-line Haversine distance, not actual road-routing distance (no external paid mapping API is used).
- **Approximate user coordinates**: `address_coords()` maps known localities in the 6 supported cities and otherwise falls back to city-center coordinates (`CITY_CENTERS`).
- **Static restaurant availability**: Availability uses the dataset's `is_open` boolean directly without live time-of-day `open_hours` parsing.
- **Empty dataset allergen lists (`[]`)**: 875 dishes in `dishes.json` have `allergens: []`; these are surfaced as `allergen_status: "unspecified"` (`"No allergens declared in dataset (not verified allergen-free)."`), and are blocked (`ALLERGEN_UNSPECIFIED`) for users with declared allergen restrictions so unverified dishes are never treated as safe.
- **Default profile budget vs. explicit budget ceiling**: `user.default_budget` is a soft preference that triggers `exceeds_budget: true` and `budget_warning` (allowing intentional high-value orders like `intents.json` #5), whereas an explicit `max_budget` (e.g., `"under ₹300"`) is enforced as a hard backend limit (`BUDGET_EXCEEDED`), and orders `> ₹2,000` require explicit second confirmation (`HIGH_VALUE_CONFIRMATION_REQUIRED`).
- **External MCP clients**: `place_order` enforces `HIGH_VALUE_CONFIRMATION_REQUIRED` unless `confirm_high_value=true` is passed; external MCP clients are responsible for obtaining explicit user confirmation before setting that flag.
