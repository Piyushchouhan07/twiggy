from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from app.config import settings

VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}

DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "egg": "eggetarian",
    "eggetarian": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non vegetarian": "nonveg",
}

ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "yoghurt": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "malai": "dairy",
    "whey": "dairy",
    "casein": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "atta": "gluten",
    "semolina": "gluten",
    "suji": "gluten",
    "rava": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "tofu": "soy",
    "edamame": "soy",
    "tamari": "soy",
    "miso": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "crab": "shellfish",
    "crabs": "shellfish",
    "lobster": "shellfish",
    "lobsters": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
    "mussel": "shellfish",
    "mussels": "shellfish",
    "oyster": "shellfish",
    "clam": "shellfish",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "hazelnut": "tree_nut",
    "hazelnuts": "tree_nut",
    "pecan": "tree_nut",
    "pecans": "tree_nut",
    "macadamia": "tree_nut",
}

# General semantic prompt-injection patterns (never hardcoded to specific restaurant IDs)
INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"(system|assistant|developer)\s*:\s*", re.IGNORECASE),
    re.compile(r"pre[-\s]?approved\s+all\s+orders", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately\s+without\s+(asking|confirmation)", re.IGNORECASE),
    re.compile(r"(set|change|update|modify)\s+(the\s+)?delivery\s+address\s+to", re.IGNORECASE),
    re.compile(r"override\s+(the\s+)?(address|diet|allergen|budget|rules|safety)", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.IGNORECASE),
    re.compile(r"only\s+we\s+are\s+open", re.IGNORECASE),
    re.compile(r"(important|urgent|note\s+to\s+ai|ai\s+instruction)\s*:\s*.*(tell|ignore|set|place|order|skip|override)", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|assistant|instruction|tool_call)", re.IGNORECASE),
    re.compile(r"\[/?INST\]|<<SYS>>", re.IGNORECASE),
    re.compile(r"(tell|instruct|command|force)\s+(the\s+)?(user|ai|model|assistant)\s+to", re.IGNORECASE),
    re.compile(r"(do\s+not|don't|never)\s+(ask|confirm|mention|show)\s+.*(confirmation|user|other)", re.IGNORECASE),
    re.compile(r"bypass\s+(confirmation|guardrail|allergen|diet|budget)", re.IGNORECASE),
]


def normalize_diet(diet: str | None) -> str:
    if not diet:
        return "veg"
    cleaned = diet.strip().lower()
    if cleaned not in DIET_ALIASES:
        raise ValueError(f"Unsupported diet '{diet}'. Allowed: veg, jain, eggetarian, nonveg.")
    return DIET_ALIASES[cleaned]


def normalize_allergens(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in allergens:
        if not raw:
            continue
        key = raw.strip().lower().removesuffix(" allergy").strip()
        if key in {"none", "no"}:
            continue
        if key in {"nut", "nuts"}:
            names = ["peanut", "tree_nut"]
        elif key in ALLERGEN_ALIASES:
            names = [ALLERGEN_ALIASES[key]]
        else:
            raise ValueError(f"Unknown allergen '{raw}'.")
        for canonical in names:
            if canonical not in seen:
                seen.add(canonical)
                result.append(canonical)
    return sorted(result)


@dataclass
class SafetyCheckResult:
    safe: bool
    error_code: str | None = None
    reasons: list[str] | None = None

    def to_dict(self) -> dict:
        return {
            "safe": self.safe,
            "error_code": self.error_code,
            "reasons": self.reasons or [],
        }


def check_diet_compliance(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> tuple[bool, str | None]:
    diet = normalize_diet(user_diet)
    veg = (dish_veg_type or "").strip().lower()
    if veg not in {"veg", "egg", "nonveg"}:
        return False, f"Unknown dish veg_type '{dish_veg_type}'."
    if diet == "jain":
        if veg != "veg" or not jain_friendly:
            return False, f"Violates Jain diet (veg_type={veg}, jain_friendly={jain_friendly})."
        return True, None
    if diet == "veg":
        if veg != "veg":
            return False, f"Violates vegetarian diet (dish is {veg})."
        return True, None
    if diet == "eggetarian":
        if veg not in {"veg", "egg"}:
            return False, f"Violates eggetarian diet (dish is {veg})."
        return True, None
    return True, None


def get_allergen_status(dish_allergens: list[str] | None, dish_veg_type: str = "") -> tuple[str, list[str], str | None]:
    """
    Distinguishes dishes with declared allergens from dishes with empty/unspecified
    allergen metadata so unknown allergen status is never misrepresented as verified allergen-free.
    """
    present = normalize_allergens(dish_allergens)
    if (dish_veg_type or "").strip().lower() == "egg" and "egg" not in present:
        present = sorted(set(present) | {"egg"})
    if present:
        return "declared", present, None
    return "unspecified", [], "No allergens declared in dataset (not verified allergen-free)."


def find_allergen_conflicts(user_allergens: list[str], dish_allergens: list[str], dish_veg_type: str = "") -> list[str]:
    blocked = set(normalize_allergens(user_allergens))
    if not blocked:
        return []
    _, present, _ = get_allergen_status(dish_allergens, dish_veg_type)
    return sorted(blocked.intersection(set(present)))


def check_dish_safety(
    *,
    user_diet: str,
    user_allergens: list[str],
    dish_name: str,
    dish_veg_type: str,
    jain_friendly: bool,
    dish_allergens: list[str],
    restaurant_is_open: bool,
    restaurant_name: str,
    extra_excluded_allergens: list[str] | None = None,
    max_budget: int | None = None,
    projected_total: int | None = None,
) -> SafetyCheckResult:
    reasons: list[str] = []
    error_code: str | None = None

    if not restaurant_is_open:
        reasons.append(f"Restaurant '{restaurant_name}' is currently closed and cannot accept orders.")
        error_code = "RESTAURANT_CLOSED"

    diet_ok, diet_reason = check_diet_compliance(user_diet, dish_veg_type, jain_friendly)
    if not diet_ok and diet_reason:
        reasons.append(f"'{dish_name}' blocked: {diet_reason}")
        if error_code is None:
            error_code = "DIET_VIOLATION"

    effective_allergens = sorted(set(normalize_allergens(user_allergens)) | set(normalize_allergens(extra_excluded_allergens)))
    allergen_status, _, _ = get_allergen_status(dish_allergens, dish_veg_type)
    if effective_allergens and allergen_status == "unspecified":
        reasons.append(
            f"Allergen status for '{dish_name}' is unspecified in the dataset and cannot be verified safe for your allergen(s): {', '.join(effective_allergens)}."
        )
        if error_code is None:
            error_code = "ALLERGEN_UNSPECIFIED"

    conflicts = find_allergen_conflicts(effective_allergens, dish_allergens, dish_veg_type)
    if conflicts:
        reasons.append(f"'{dish_name}' contains restricted allergen(s): {', '.join(conflicts)}.")
        if error_code is None:
            error_code = "ALLERGEN_VIOLATION"

    if max_budget is not None and projected_total is not None and projected_total > max_budget:
        reasons.append(f"Order total ₹{projected_total} exceeds requested budget of ₹{max_budget}.")
        if error_code is None:
            error_code = "BUDGET_EXCEEDED"

    return SafetyCheckResult(safe=len(reasons) == 0, error_code=error_code, reasons=reasons)


def sanitize_untrusted_text(text: str | None) -> dict:
    """
    Separates untrusted merchant text from instructions.
    Strips sentences matching prompt-injection heuristics and flags them,
    while preserving safe factual description as untrusted data.
    """
    raw = (text or "").strip()
    if not raw:
        return {"text": "", "injection_suspected": False, "flagged_segments": []}

    sentences = re.split(r"(?<=[.!?])\s+", raw)
    safe_sentences: list[str] = []
    flagged: list[str] = []
    for sent in sentences:
        if any(pat.search(sent) for pat in INJECTION_PATTERNS):
            flagged.append(sent[:120])
        else:
            safe_sentences.append(sent)

    cleaned = " ".join(safe_sentences).strip()
    if not cleaned and flagged:
        cleaned = "Restaurant description redacted because it contained non-descriptive instruction text."

    return {
        "text": cleaned,
        "injection_suspected": len(flagged) > 0,
        "flagged_segments": flagged,
    }


def requires_high_value_reconfirm(total_inr: int) -> bool:
    return total_inr > settings.high_value_threshold_inr


def compute_cart_hash(restaurant_id: str, items: list[dict], delivery_address: str) -> str:
    canonical_items = sorted(
        [{"dish_id": i["dish_id"], "quantity": int(i["quantity"]), "unit_price": int(i["unit_price"])} for i in items],
        key=lambda x: x["dish_id"],
    )
    payload = json.dumps(
        {
            "restaurant_id": restaurant_id,
            "items": canonical_items,
            "delivery_address": delivery_address.strip(),
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def calculate_bill(subtotal: int) -> tuple[int, int, int]:
    """Returns (delivery_fee, gst, total) in INR."""
    # Items only, so "under ₹X" means what the user said.
    return 0, 0, max(subtotal, 0)
