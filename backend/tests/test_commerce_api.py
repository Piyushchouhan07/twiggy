from __future__ import annotations

import asyncio
import httpx

from app.commerce import place_order_service, preview_order_service
from app.db import SessionLocal
from app.models import User
from app.simulator import simulator

BASE_URL = "http://127.0.0.1:8000"


def test_commerce_filters_eta_and_closed_rules():
    with httpx.Client(timeout=10) as client:
        tok = client.post(
            f"{BASE_URL}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300},
        ).json()["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        # Filtered search: veg, max price 300, spicy >= 3, ETA <= 45
        res = client.get(
            f"{BASE_URL}/api/restaurants",
            headers=hdr,
            params={"city": "Bengaluru", "max_price": 300, "min_spice_level": 3, "max_eta_minutes": 45, "open_only": True},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["count"] >= 1
        for r in body["restaurants"]:
            assert r["is_open"] is True
            assert r["distance_km"] >= 0
            assert r["eta_minutes"] <= 45
            for d in r["matching_dishes"]:
                assert d["veg_type"] == "veg"
                assert "peanut" not in d["allergens"]
                assert d["price"] <= 300
                assert d["spice_level"] >= 3

        # Closed restaurant R013 cannot take orders
        menu = client.get(f"{BASE_URL}/api/restaurants/R013/menu", headers=hdr).json()
        assert menu["restaurant"]["is_open"] is False
        first_dish = menu["dishes"][0]["id"]
        closed_add = client.post(f"{BASE_URL}/api/cart/items", headers=hdr, json={"dish_id": first_dish})
        assert closed_add.status_code == 409
        assert closed_add.json()["detail"]["error_code"] == "RESTAURANT_CLOSED"

        # Group order bonus: create link, friend adds dish, host imports safely
        grp = client.post(f"{BASE_URL}/api/group-orders", headers=hdr, json={"restaurant_id": "R001", "title": "Sprint Lunch"})
        assert grp.status_code == 200
        code = grp.json()["code"]
        add_safe = client.post(
            f"{BASE_URL}/api/group-orders/{code}/items",
            json={"participant_name": "Rohan", "dish_id": "D0003", "quantity": 1},
        )
        assert add_safe.status_code == 200
        # Friend adds non-veg dish D0002 -> host import skips unsafe dish for veg host!
        client.post(
            f"{BASE_URL}/api/group-orders/{code}/items",
            json={"participant_name": "Sam", "dish_id": "D0002", "quantity": 1},
        )
        imp = client.post(f"{BASE_URL}/api/group-orders/{code}/import-to-cart", headers=hdr)
        assert imp.status_code == 200
        assert len(imp.json()["added"]) == 1
        assert len(imp.json()["skipped"]) == 1


def test_order_lifecycle_simulator_reaches_delivered():
    with httpx.Client(timeout=10) as client:
        r = client.post(
            f"{BASE_URL}/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 600},
        ).json()
        uid = r["user_id"]
        tok = r["token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        client.post(f"{BASE_URL}/api/cart/items", headers=hdr, json={"dish_id": "D0001", "quantity": 1})

    with SessionLocal() as db:
        user = db.get(User, uid)
        assert user is not None
        prev = preview_order_service(db, user)
        assert prev.ok and prev.confirmation_id
        order = place_order_service(db, user, confirmation_id=prev.confirmation_id)
        assert order.ok and order.status == "PLACED"
        oid = order.order_id
        assert oid is not None

    async def run_sim():
        simulator.start_for_order(oid, step_seconds=0.06)
        await asyncio.sleep(1.0)

    asyncio.run(run_sim())

    with httpx.Client(timeout=10) as client:
        tracked = client.get(f"{BASE_URL}/api/orders/{oid}", headers=hdr).json()
        assert tracked["status"] == "DELIVERED"
        statuses = [e["status"] for e in tracked["events"]]
        assert statuses == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        # Cannot cancel delivered order
        canc = client.post(f"{BASE_URL}/api/orders/{oid}/cancel", headers=hdr)
        assert canc.status_code == 400
