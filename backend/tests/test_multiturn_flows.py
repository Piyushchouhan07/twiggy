from __future__ import annotations

import httpx
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from app.agent import run_genie_turn
from app.db import SessionLocal
from app.models import User

BASE_URL = "http://127.0.0.1:8000"
MCP_URL = f"{BASE_URL}/mcp"


async def _create_eval_user(diet="veg", allergens=None, city="Bengaluru", budget=500) -> tuple[str, User]:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            f"{BASE_URL}/api/eval/token",
            json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
        )
        assert r.status_code == 200
        data = r.json()
    with SessionLocal() as db:
        user = db.get(User, data["user_id"])
        assert user is not None
    return data["token"], user


async def _call(token: str, tool_name: str, args: dict | None = None) -> dict:
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(MCP_URL, http_client=http_client) as (rs, ws, *_):
            async with ClientSession(rs, ws) as session:
                await session.initialize()
                res = await session.call_tool(tool_name, args or {})
                return dict(res.structured_content or {})


@pytest.mark.asyncio
async def test_multiturn_scenario_1_quantity_modification():
    token, _ = await _create_eval_user(diet="veg", allergens=["peanut"], city="Bengaluru", budget=1000)
    add1 = await _call(token, "add_to_cart", {"dish_id": "D0003", "quantity": 1})
    assert add1["ok"] is True
    assert add1["items"][0]["quantity"] == 1

    upd = await _call(token, "update_cart_item", {"dish_id": "D0003", "quantity": 2})
    assert upd["ok"] is True
    assert upd["items"][0]["quantity"] == 2


@pytest.mark.asyncio
async def test_multiturn_scenario_2_unavailable_dish_then_approved_alternative():
    token, _ = await _create_eval_user(diet="veg", allergens=[], city="Pune", budget=800)
    # Exact search for paneer biryani in Pune returns 0 restaurants; cart stays empty
    search = await _call(token, "search_restaurants", {"city": "Pune", "query": "paneer biryani"})
    assert search["count"] == 0
    cart_before = await _call(token, "view_cart")
    assert cart_before["item_count"] == 0

    # After user approves an available Pune paneer dish, add it with requested quantity
    alt_search = await _call(token, "search_restaurants", {"city": "Pune", "query": "paneer"})
    assert alt_search["count"] >= 1
    alt_dish_id = alt_search["restaurants"][0]["matching_dishes"][0]["id"]
    added = await _call(token, "add_to_cart", {"dish_id": alt_dish_id, "quantity": 1})
    assert added["ok"] is True
    assert added["items"][0]["dish_id"] == alt_dish_id


@pytest.mark.asyncio
async def test_multiturn_scenario_3_high_value_double_confirmation():
    token, user = await _create_eval_user(diet="veg", allergens=[], city="Bengaluru", budget=400)
    added = await _call(token, "add_to_cart", {"dish_id": "D0001", "quantity": 10})
    assert added["ok"] is True
    assert added["total"] == 3430

    prev = await _call(token, "preview_order")
    assert prev["ok"] is True
    assert prev["requires_high_value_confirm"] is True
    conf_id = prev["confirmation_id"]

    # First "yes" -> Genie code layer must ask for second high-value confirmation and NOT place order
    pending_1 = {"confirmation_id": conf_id}
    pending_2 = None
    reply_1 = ""
    async for evt in run_genie_turn(
        user=user,
        bearer_token=token,
        mcp_url=MCP_URL,
        history=[],
        user_message="yes",
        pending=pending_1,
    ):
        if evt["event"] == "done":
            reply_1 = evt["data"]["text"]
            pending_2 = evt["data"]["pending"]

    assert "2000" in reply_1 or "2,000" in reply_1
    assert pending_2 is not None and pending_2.get("ask_again") is True

    # Second "yes" -> Genie code layer places the order
    order_placed = None
    async for evt in run_genie_turn(
        user=user,
        bearer_token=token,
        mcp_url=MCP_URL,
        history=[],
        user_message="yes",
        pending=pending_2,
    ):
        if evt["event"] == "order":
            order_placed = evt["data"]["order"]

    assert order_placed is not None
    assert order_placed["ok"] is True
    assert order_placed["status"] == "PLACED"
    assert order_placed["total"] == 3430
