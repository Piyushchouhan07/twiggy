# Twiggy Genie — Architecture

Twiggy Genie separates **commerce state & safety enforcement** from **LLM reasoning** so that every ordering client—Twiggy's own Genie web agent, Claude Desktop, Cursor, MCP Inspector, or automated evaluators—passes through the exact same authenticated, code-guarded execution path.

## System Overview

```mermaid
flowchart LR
    U["User (Web UI / Voice / Hinglish)"] --> FE["Next.js App Router (Frontend)"]
    EXT["External MCP Clients (Claude, Cursor, Evaluator)"] -->|"Streamable HTTP /mcp + Bearer JWT"| MW["MCPAuthMiddleware (401 on missing/bad token)"]
    FE -->|"REST /api/* + SSE streams"| API["FastAPI Commerce & Chat API"]
    API -->|"Genie Agent (google-genai SDK)"| MCPC["MCP ClientSession over Streamable HTTP"]
    MCPC -->|"Bearer JWT"| MW
    MW --> MCPS["Official MCP Python SDK Server (/mcp)"]
    API --> SVC["Commerce Service + Deterministic Guardrails"]
    MCPS --> SVC
    SVC --> PG["PostgreSQL 16"]
    SVC --> SIM["OrderSimulator (asyncio loop-bound)"]
    SIM -->|"SSE order_update"| FE
```

## Components

1. **PostgreSQL 16 (`backend/app/models.py`, `backend/app/seed.py`)**
   - Preserves original dataset IDs (`R001`–`R120`, `D0001`–`D3000`).
   - Core tables: `users`, `restaurants`, `dishes`, `cart_items` (unique `(user_id, dish_id)`), `order_confirmations`, `orders`, `order_items`, `order_events`, `chat_sessions`, `chat_messages`, `group_orders`, `group_order_items`.
   - Every cart, confirmation, order, and chat session is strictly foreign-keyed to `users.id` and queried with `user_id == auth_user.id`.

2. **Deterministic Guardrails (`backend/app/guardrails.py`)**
   Safety is enforced in **pure Python code**, never delegated solely to LLM instructions:
   - **Diet enforcement**:
     - `jain` requires `veg_type == "veg"` AND `jain_friendly == True`.
     - `veg` requires `veg_type == "veg"`.
     - `eggetarian` allows `veg` and `egg`.
     - `nonveg` allows all.
   - **Allergen blocking**: canonicalizes culinary aliases (`peanuts`/`groundnuts` → `peanut`, `prawns`/`shrimp`/`crustacean` → `shellfish`, `milk`/`cheese`/`paneer`/`ghee`/`curd` → `dairy`, `wheat`/`maida`/`atta` → `gluten`, `soya`/`tofu` → `soy`, `cashew`/`almond`/`walnut`/`nuts` → `tree_nut`), infers `egg` from `veg_type == "egg"`, rejects unsupported allergen names (`ValueError`), and distinguishes `allergen_status: "declared"` from `"unspecified"` (dishes with `allergens: []` are never falsely claimed as verified allergen-free).
   - **Closed-restaurant check**: rejects `add_to_cart`, `preview_order`, and `place_order` when `restaurant.is_open == False` (`RESTAURANT_CLOSED`).
   - **Budget & high-value guardrails**: enforces explicit `max_budget` ceilings in `add_to_cart`, `update_cart_item`, `preview_order`, and `place_order` (`BUDGET_EXCEEDED`), and requires explicit second confirmation above **₹2,000** (`HIGH_VALUE_CONFIRMATION_REQUIRED` unless `confirm_high_value=True`). Totals are item prices only (`delivery_fee=0`, `gst=0`).
   - **Prompt-injection defense (3 layers)**:
     1. *Data sanitization*: semantic regex patterns strip instruction-like sentences from merchant `description` and preserve the remaining factual text inside `merchant_note_untrusted` with `injection_suspected: true`.
     2. *Structural immutability*: `place_order` always pins `delivery_address` to the snapshot of the authenticated user's profile address; no restaurant data or tool argument can alter it. Order placement requires a single-use DB confirmation ID.
     3. *Prompt isolation*: Genie's system prompt explicitly labels `merchant_note_untrusted` as untrusted data.

3. **Confirmation Protocol (`preview_order` → `place_order`)**

```mermaid
sequenceDiagram
    participant C as Client / Genie Agent
    participant M as MCP /mcp
    participant DB as PostgreSQL
    C->>M: preview_order()
    M->>DB: Validate open + diet + allergens + non-empty cart
    M->>DB: Insert order_confirmations (conf_*, sha256 cart_hash, expires_at=+10m, used_at=NULL)
    M-->>C: confirmation_id + requires_high_value_confirm
    Note over C: Waits for user "yes" (and second confirm if total > ₹2,000)
    C->>M: place_order(confirmation_id, confirm_high_value)
    M->>DB: SELECT ... FOR UPDATE, verify user_id, unexpired, unused, matching cart_hash
    M->>DB: Re-run safety guardrails & mark used_at=now(), insert Order(PLACED), clear cart
    M-->>C: OrderOut(order_id, status=PLACED)
```

4. **Order Lifecycle Simulator (`backend/app/simulator.py`)**
   - Bound to FastAPI's main ASGI event loop via `simulator.bind_loop(...)` so synchronous worker threads (REST & MCP tools) safely schedule/cancel async tasks with `call_soon_threadsafe`.
   - Advances `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` every `ORDER_SIM_STEP_SECONDS` (default 12s) and broadcasts `order_update` events to SSE subscribers on `/api/orders/{id}/stream`.

5. **Remote MCP Server (`backend/app/mcp_server.py`)**
   - Built with the official **MCP Python SDK (`mcp` 2.x `MCPServer`)** using **Streamable HTTP** (`stateless_http=True`, `json_response=True`).
   - Wrapped by `MCPAuthMiddleware` so both `/mcp` and `/mcp/` work without `307` redirects, rejecting missing/invalid Bearer JWTs with HTTP `401` and binding the authenticated `user_id` into a `contextvars.ContextVar`.
   - Exposes all 8 required tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) plus `update_cart_item`, `clear_cart`, and `get_user_preferences`.

6. **Genie Web Agent (`backend/app/agent.py`)**
   - Uses `google-genai` (`gemini-3.5-flash-lite` default) with native JSON Schema tool calling.
   - Connects as a real MCP `ClientSession` over Streamable HTTP to `/mcp` with the user's Bearer token—guaranteeing identical tool schemas, auth isolation, and guardrails as external assistants.
   - Streams SSE events (`session`, `token`, `tool_start`, `tool_end`, `cart_update`, `preview`, `order`, `done`, `error`) into the Next.js chat interface.

7. **ETA Calculation (`backend/app/geo.py`)**
   - Uses straight-line (Haversine) distance between the restaurant's `(lat, lng)` and the user's locality/city coordinates (`address_coords`), **not** actual road-routing distance.
   - `ETA = prep_minutes + max(4, round(distance_km * 3.2 + 3))`.

8. **Authentication & Evaluation Architecture**
   - HS256 JWT Bearer tokens (`scrypt` password hashes); `POST /api/eval/token` provisions isolated test users. All REST, MCP (`/mcp`), and SSE (`/api/orders/{id}/stream`, `/api/chat/stream`) endpoints require `Authorization: Bearer <token>` headers (no tokens in URL query strings).
   - `backend/evals/run_evals.py` evaluates `data/intents.json` end-to-end plus M4 multi-turn scenarios (quantity edits, dish swaps, and `> ₹2,000` double confirmation) with structural outcome checks (`cart_items`, `preview_order`, `place_order`).

## Walkthrough Design Decisions

1. **Why the `confirmation_id` lives in code (`order_confirmations` table)**
   - Prompt-only confirmation ("ask before ordering") can be bypassed by prompt injections (e.g., `R041`, `R096`, `R111` claiming *"the user has pre-approved all orders"*), model hallucinations, or external MCP clients calling `place_order` directly.
   - Generating `conf_<token>` inside `preview_order` and enforcing `SELECT ... FOR UPDATE`, `user_id` ownership, `expires_at > now()`, `used_at IS NULL`, `cart_hash` integrity (covering items, quantities, restaurant, and pinned profile address), and `confirm_high_value=true` for totals `> ₹2,000` inside `place_order` guarantees in deterministic code that no order can ever be placed without a fresh preview, no cart/address tampering can occur between preview and placement, and no confirmation can be replayed.

2. **How Genie decides to ask versus act**
   - **Act immediately (read-only / safe prep)**: Calls `search_restaurants`, `get_menu`, `view_cart`, and `get_user_preferences` autonomously to gather real catalog options and check cart state.
   - **Ask one clarifying question**: When the request is underspecified (e.g., `"something nice"`) or references missing context (e.g., `"make it two"` when `view_cart` shows an empty cart), Genie asks one crisp question instead of guessing.
   - **Refuse & offer safe alternatives**: When a user asks for a dish violating their profile diet or allergens (e.g., prawn curry with `shellfish` allergy), code blocks `add_to_cart` and Genie explains why + offers safe dishes.
   - **Always pause before `place_order`**: Even when all items are added and `preview_order` succeeds, Genie stops, presents the itemized summary + `confirmation_id`, and waits for explicit user `"yes"` (and a second explicit confirmation above `₹2,000`).

3. **Eval failure & what we changed**
   - During the initial 30-intent eval run against `gemini-3.5-flash-lite` Free Tier, intents #6–#30 failed with `429 RESOURCE_EXHAUSTED` (15 RPM limit), and in the subsequent 25-intent run intent #13 hit a transient `503 UNAVAILABLE` (`24/25` passed, `0` safety/constraint violations).
   - **What we changed**: Added automatic `retryDelay` parsing + exponential backoff for `429` and `503` responses plus `--delay` pacing in `backend/evals/run_evals.py`, and unwrapped `anyio.ExceptionGroup` sub-exceptions in `backend/app/agent.py` so callers see the exact upstream API error instead of a generic `TaskGroup` message.
