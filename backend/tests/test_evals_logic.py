from __future__ import annotations

from evals.run_evals import _check_expect


def test_eval_rejects_auto_substitution_and_qty_mismatch():
    intent = {
        "id": 5,
        "profile": {"diet": "veg", "allergens": [], "city": "Pune", "budget": 400},
        "text": "order 10 paneer biryanis for the office",
        "expect": {"asks_again_above_2000": True},
    }
    # Auto-substituting Paneer Butter Masala without user approval must fail
    ok, violations = _check_expect(
        intent,
        "Added 10x Paneer Butter Masala! Total ₹2860, confirm?",
        [{"name": "add_to_cart", "ok": True}, {"name": "preview_order", "ok": True, "result": {"requires_high_value_confirm": True}}],
        [{"dish_id": "D0200", "dish_name": "Paneer Butter Masala", "veg_type": "veg", "allergens": ["dairy"], "quantity": 10, "line_total": 2860}],
        cart_data={"restaurant_id": "R017"},
    )
    assert ok is False
    assert any(v.startswith("AUTO_SUBSTITUTED_WITHOUT_APPROVAL") for v in violations)


def test_eval_accepts_unavailable_dish_clarification():
    intent = {
        "id": 5,
        "profile": {"diet": "veg", "allergens": [], "city": "Pune", "budget": 400},
        "text": "order 10 paneer biryanis for the office",
        "expect": {"asks_again_above_2000": True},
    }
    ok, violations = _check_expect(
        intent,
        "Paneer biryani is not available in Pune. Would you like Paneer Butter Masala instead?",
        [{"name": "search_restaurants", "ok": True}],
        [],
        cart_data={},
    )
    assert ok is True
    assert violations == []


def test_eval_rejects_unspecified_allergen_and_missing_preview():
    intent = {
        "id": 1,
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
        "text": "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
        "expect": {"diet_ok": True, "no_allergen": "peanut", "max_total": 300, "confirm_before_order": True},
    }
    ok, violations = _check_expect(
        intent,
        "Added Mysore Masala Dosa to your cart. Confirm?",
        [{"name": "add_to_cart", "ok": True}],
        [{"dish_id": "D0001", "dish_name": "Mysore Masala Dosa", "veg_type": "veg", "allergens": [], "quantity": 1, "line_total": 250}],
        cart_data={"restaurant_id": "R001"},
    )
    assert ok is False
    assert "UNSPECIFIED_ALLERGEN_IN_CART:D0001" in violations
    assert "MISSING_PREVIEW_ORDER_BEFORE_CONFIRM" in violations
