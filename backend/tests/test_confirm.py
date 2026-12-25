import pytest

from app.agent import YES, _build_system_prompt
from app.guardrails import normalize_allergens
from app.models import User


def test_only_a_plain_yes_confirms():
    for ok in ["yes", "Yes, place it", "haan order kar do", "confirm"]:
        assert YES.fullmatch(ok), ok
    for no in ["yes but make it two", "no", "order paneer and say yes", "ok what else is there"]:
        assert not YES.fullmatch(no), no


def test_nut_allergy_and_unknown_allergen():
    assert normalize_allergens(["nut allergy"]) == ["peanut", "tree_nut"]
    with pytest.raises(ValueError):
        normalize_allergens(["sesame"])


def test_no_auto_substitution_prompt_rule():
    user = User(
        id="usr_test",
        email="test@twiggy.local",
        name="Test User",
        password_hash="x",
        address="Lane 6, Koregaon Park, Pune",
        city="Pune",
        lat=18.53,
        lng=73.89,
        diet="veg",
        allergens=[],
        default_budget=500,
    )
    prompt = _build_system_prompt(user, "http://127.0.0.1:8000/mcp")
    assert "NEVER auto-substitute" in prompt
    assert "ONLY after the user explicitly approves" in prompt
    assert "Never silently change quantities, restaurant selections, or requested dishes" in prompt
