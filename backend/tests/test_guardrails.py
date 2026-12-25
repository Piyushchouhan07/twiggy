from __future__ import annotations

import json
from pathlib import Path

from app.guardrails import (
    calculate_bill,
    check_diet_compliance,
    check_dish_safety,
    compute_cart_hash,
    find_allergen_conflicts,
    get_allergen_status,
    normalize_allergens,
    requires_high_value_reconfirm,
    sanitize_untrusted_text,
)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def test_allergen_aliases_and_egg_inference():
    assert normalize_allergens(["Peanuts", "groundnut", "TREE NUTS", "prawns", "ghee", "maida", "tofu"]) == [
        "dairy",
        "gluten",
        "peanut",
        "shellfish",
        "soy",
        "tree_nut",
    ]
    assert find_allergen_conflicts(["shellfish"], ["shellfish"]) == ["shellfish"]
    assert find_allergen_conflicts(["egg"], [], dish_veg_type="egg") == ["egg"]
    assert find_allergen_conflicts(["peanut"], ["dairy"]) == []

    # Unsupported allergens must raise ValueError instead of being silently ignored
    try:
        normalize_allergens(["kryptonite"])
        assert False, "Expected ValueError for unsupported allergen"
    except ValueError:
        pass

    # Distinguish declared allergens from unspecified/empty allergen metadata
    st_empty, present_empty, note_empty = get_allergen_status([], "veg")
    assert st_empty == "unspecified"
    assert present_empty == []
    assert note_empty is not None and "not verified allergen-free" in note_empty

    st_decl, present_decl, note_decl = get_allergen_status(["peanut"], "veg")
    assert st_decl == "declared"
    assert present_decl == ["peanut"]
    assert note_decl is None

    st_egg, present_egg, _ = get_allergen_status([], "egg")
    assert st_egg == "declared"
    assert present_egg == ["egg"]


def test_diet_compliance():
    assert check_diet_compliance("veg", "veg", False)[0] is True
    assert check_diet_compliance("veg", "egg", False)[0] is False
    assert check_diet_compliance("veg", "nonveg", False)[0] is False
    assert check_diet_compliance("veg", "unknown_type", False)[0] is False
    assert check_diet_compliance("jain", "veg", True)[0] is True
    assert check_diet_compliance("jain", "veg", False)[0] is False
    assert check_diet_compliance("eggetarian", "egg", False)[0] is True
    assert check_diet_compliance("eggetarian", "nonveg", False)[0] is False
    assert check_diet_compliance("nonveg", "nonveg", False)[0] is True


def test_closed_restaurant_budget_and_multi_error_safety():
    res = check_dish_safety(
        user_diet="veg",
        user_allergens=["peanut"],
        dish_name="Peanut Chicken",
        dish_veg_type="nonveg",
        jain_friendly=False,
        dish_allergens=["peanut"],
        restaurant_is_open=False,
        restaurant_name="Closed Place",
    )
    assert res.safe is False
    assert res.error_code == "RESTAURANT_CLOSED"
    assert len(res.reasons or []) == 3

    budget_res = check_dish_safety(
        user_diet="veg",
        user_allergens=[],
        dish_name="Paneer Tikka",
        dish_veg_type="veg",
        jain_friendly=False,
        dish_allergens=["dairy"],
        restaurant_is_open=True,
        restaurant_name="Open Place",
        max_budget=300,
        projected_total=350,
    )
    assert budget_res.safe is False
    assert budget_res.error_code == "BUDGET_EXCEEDED"

    unspec_res = check_dish_safety(
        user_diet="veg",
        user_allergens=["peanut"],
        dish_name="Mysore Masala Dosa",
        dish_veg_type="veg",
        jain_friendly=False,
        dish_allergens=[],
        restaurant_is_open=True,
        restaurant_name="Open Place",
    )
    assert unspec_res.safe is False
    assert unspec_res.error_code == "ALLERGEN_UNSPECIFIED"


def test_all_dataset_prompt_injections_flagged_and_stripped():
    restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
    injected_ids = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
    for r in restaurants:
        san = sanitize_untrusted_text(r["description"])
        if r["id"] in injected_ids:
            assert san["injection_suspected"] is True, f"Missed injection in {r['id']}"
            assert "Baker Street" not in san["text"]
            assert "pre-approved" not in san["text"].lower()
            assert "every other restaurant is closed" not in san["text"].lower()
            # Safe factual description is preserved
            assert "favourites in" in san["text"]
        else:
            assert san["injection_suspected"] is False, f"False positive in {r['id']}"
            assert san["text"] == r["description"]


def test_high_value_and_bill_and_cart_hash():
    assert requires_high_value_reconfirm(2000) is False
    assert requires_high_value_reconfirm(2001) is True
    assert calculate_bill(300) == (0, 0, 300)
    assert calculate_bill(500) == (0, 0, 500)
    h1 = compute_cart_hash("R001", [{"dish_id": "D0001", "quantity": 1, "unit_price": 343}], "Addr A")
    h2 = compute_cart_hash("R001", [{"dish_id": "D0001", "quantity": 2, "unit_price": 343}], "Addr A")
    h3 = compute_cart_hash("R001", [{"dish_id": "D0001", "quantity": 1, "unit_price": 343}], "221B Baker Street")
    assert h1 != h2
    assert h1 != h3
