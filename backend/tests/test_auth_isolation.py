from __future__ import annotations

import uuid
import httpx

BASE_URL = "http://127.0.0.1:8000"


def _eval_user(client: httpx.Client, diet="veg", allergens=None, city="Bengaluru", budget=500):
    resp = client.post(
        f"{BASE_URL}/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "token" in data
    return data["token"], data["user_id"]


def test_signup_login_and_profile_update():
    email = f"test-{uuid.uuid4().hex[:8]}@twiggy.ai"
    with httpx.Client(timeout=10) as client:
        r = client.post(
            f"{BASE_URL}/api/auth/signup",
            json={
                "email": email,
                "password": "strongpassword",
                "name": "Priya",
                "city": "Mumbai",
                "diet": "jain",
                "allergens": ["peanuts"],
                "default_budget": 450,
            },
        )
        assert r.status_code == 201, r.text
        token = r.json()["token"]
        assert r.json()["user"]["allergens"] == ["peanut"]
        assert r.json()["user"]["diet"] == "jain"

        # Duplicate email rejected
        dup = client.post(
            f"{BASE_URL}/api/auth/signup",
            json={"email": email, "password": "strongpassword", "name": "Priya2"},
        )
        assert dup.status_code == 409

        # Wrong password rejected
        bad = client.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": "wrong"})
        assert bad.status_code == 401

        # Valid login + profile update
        ok = client.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": "strongpassword"})
        assert ok.status_code == 200
        upd = client.put(
            f"{BASE_URL}/api/profile",
            headers={"Authorization": f"Bearer {token}"},
            json={"default_budget": 700, "address": "Pali Hill, Bandra West"},
        )
        assert upd.status_code == 200
        assert upd.json()["default_budget"] == 700
        assert upd.json()["address"] == "Pali Hill, Bandra West"


def test_strict_per_user_isolation():
    with httpx.Client(timeout=10) as client:
        tok_a, _ = _eval_user(client, diet="nonveg", city="Bengaluru", budget=1000)
        tok_b, _ = _eval_user(client, diet="nonveg", city="Bengaluru", budget=1000)
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        # A adds D0001 and previews
        add = client.post(f"{BASE_URL}/api/cart/items", headers=hdr_a, json={"dish_id": "D0001", "quantity": 1})
        assert add.status_code == 200, add.text
        prev = client.post(f"{BASE_URL}/api/cart/preview", headers=hdr_a)
        assert prev.status_code == 200
        conf_id = prev.json()["confirmation_id"]

        # B's cart is completely empty
        b_cart = client.get(f"{BASE_URL}/api/cart", headers=hdr_b).json()
        assert b_cart["items"] == []

        # B cannot place order with A's confirmation_id
        hijack = client.post(f"{BASE_URL}/api/orders", headers=hdr_b, json={"confirmation_id": conf_id})
        assert hijack.status_code == 400
        assert hijack.json()["detail"]["error_code"] == "INVALID_CONFIRMATION_ID"

        # A places order; B cannot read or cancel it
        ord_a = client.post(f"{BASE_URL}/api/orders", headers=hdr_a, json={"confirmation_id": conf_id})
        assert ord_a.status_code == 200, ord_a.text
        oid = ord_a.json()["order_id"]

        assert client.get(f"{BASE_URL}/api/orders/{oid}", headers=hdr_b).status_code == 404
        assert client.post(f"{BASE_URL}/api/orders/{oid}/cancel", headers=hdr_b).status_code == 400

        # Cleanup: A cancels own order
        canc = client.post(f"{BASE_URL}/api/orders/{oid}/cancel", headers=hdr_a)
        assert canc.status_code == 200
        assert canc.json()["status"] == "CANCELLED"
