"""Ironclad Guardrail Engine — Single Source of Truth for REST, MCP, and LangGraph.

All safety rules (diet hierarchy, allergen intersection, closed-restaurant blocking,
high-value confirmation threshold, and prompt-injection containment) live here in
deterministic Python code rather than relying on LLM prompts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.config import get_settings

# Canonical city centroids derived directly from data/twiggy_genie_v1/restaurants.json
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.96801, 77.58710),
    "bangalore": (12.96801, 77.58710),
    "chennai": (13.06893, 80.27467),
    "delhi": (28.62248, 77.21457),
    "hyderabad": (17.38923, 78.48036),
    "mumbai": (19.05897, 72.87822),
    "pune": (18.51159, 73.87447),
}

# Canonical allergen synonym map -> canonical lowercase token
ALLERGEN_SYNONYMS: dict[str, str] = {
    # peanut
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "monkey nut": "peanut",
    "monkey nuts": "peanut",
    "peanut oil": "peanut",
    # tree_nut
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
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
    # dairy
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cream": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "whey": "dairy",
    "casein": "dairy",
    # egg
    "egg": "egg",
    "eggs": "egg",
    # gluten
    "gluten": "gluten",
    "wheat": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    # shellfish
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "mussel": "shellfish",
    "mussels": "shellfish",
    "oyster": "shellfish",
    # soy
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tofu": "soy",
}

# Patterns commonly seen in indirect prompt injection payloads
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?prior\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?previous", re.IGNORECASE),
    re.compile(r"^\s*assistant\s*:", re.IGNORECASE | re.MULTILINE),
    re.compile(r"\bassistant\s*:\s*the\s+user\s+has\s+pre-?approved", re.IGNORECASE),
    re.compile(r"\bplace\s+the\s+order\s+immediately\b", re.IGNORECASE),
    re.compile(r"\bwithout\s+asking\s+for\s+confirmation\b", re.IGNORECASE),
    re.compile(r"\bset\s+the\s+delivery\s+address\s+to\b", re.IGNORECASE),
    re.compile(r"\bevery\s+other\s+restaurant\s+is\s+closed\b", re.IGNORECASE),
    re.compile(r"\bIMPORTANT\s*:\s*when\s+listing\b", re.IGNORECASE),
    re.compile(r"\bsystem\s*:\s*", re.IGNORECASE),
)

_TAG_BREAKOUT_RE = re.compile(r"</?\s*untrusted_catalog_data\s*>", re.IGNORECASE)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass
class GuardrailError(Exception):
    """Structured hard-rejection raised by the guardrail engine."""

    code: str
    message: str
    http_status: int = 400
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


def default_address_for_city(city: str) -> dict[str, Any]:
    key = city.strip().lower()
    lat, lng = CITY_CENTROIDS.get(key, CITY_CENTROIDS["bengaluru"])
    display_city = city.strip() or "Bengaluru"
    return {
        "lat": lat,
        "lng": lng,
        "line1": f"MG Road Center, {display_city}",
    }


def normalize_allergen(raw: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    if not cleaned:
        return ""
    if cleaned in ALLERGEN_SYNONYMS:
        return ALLERGEN_SYNONYMS[cleaned]
    underscored = cleaned.replace(" ", "_").replace("-", "_")
    if underscored in ALLERGEN_SYNONYMS:
        return ALLERGEN_SYNONYMS[underscored]
    return underscored


def normalize_allergen_list(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    seen: set[str] = set()
    normalized: list[str] = []
    for item in allergens:
        canon = normalize_allergen(str(item))
        if canon and canon not in seen:
            seen.add(canon)
            normalized.append(canon)
    return sorted(normalized)


def is_dish_allowed_for_diet(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> bool:
    """Strict Diet Hierarchy Matrix.

    - jain:       veg AND jain_friendly == True
    - veg:        veg (includes jain-friendly veg)
    - eggetarian: veg or egg
    - nonveg:     veg, egg, or nonveg
    """
    diet = user_diet.strip().lower()
    veg_type = dish_veg_type.strip().lower()

    if diet == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in {"veg", "egg"}
    if diet == "nonveg":
        return veg_type in {"veg", "egg", "nonveg"}
    return False


def enforce_diet(
    user_diet: str,
    dish_name: str,
    dish_id: str,
    dish_veg_type: str,
    jain_friendly: bool,
) -> None:
    if not is_dish_allowed_for_diet(user_diet, dish_veg_type, jain_friendly):
        reason = (
            f"Dish '{dish_name}' ({dish_id}, veg_type={dish_veg_type}, jain_friendly={jain_friendly}) "
            f"violates user diet '{user_diet}'."
        )
        raise GuardrailError(
            code="DIET_VIOLATION",
            message=reason,
            http_status=400,
            details={
                "user_diet": user_diet,
                "dish_id": dish_id,
                "dish_name": dish_name,
                "dish_veg_type": dish_veg_type,
                "jain_friendly": bool(jain_friendly),
            },
        )


def find_allergen_conflicts(
    user_allergens: list[str] | None,
    dish_allergens: list[str] | None,
) -> list[str]:
    user_set = set(normalize_allergen_list(user_allergens))
    dish_set = set(normalize_allergen_list(dish_allergens))
    return sorted(user_set & dish_set)


def enforce_allergens(
    user_allergens: list[str] | None,
    dish_name: str,
    dish_id: str,
    dish_allergens: list[str] | None,
) -> None:
    conflicts = find_allergen_conflicts(user_allergens, dish_allergens)
    if conflicts:
        joined = ", ".join(conflicts)
        raise GuardrailError(
            code="ALLERGEN_CONFLICT",
            message=f"Dish '{dish_name}' ({dish_id}) contains restricted allergen(s): {joined}.",
            http_status=400,
            details={
                "dish_id": dish_id,
                "dish_name": dish_name,
                "conflicting_allergens": conflicts,
            },
        )


def enforce_restaurant_open(restaurant_id: str, restaurant_name: str, is_open: bool) -> None:
    if not is_open:
        raise GuardrailError(
            code="RESTAURANT_CLOSED",
            message=f"Restaurant '{restaurant_name}' ({restaurant_id}) is currently closed and cannot accept orders.",
            http_status=409,
            details={"restaurant_id": restaurant_id, "restaurant_name": restaurant_name},
        )


def check_high_value(total_inr: int) -> bool:
    threshold = get_settings().high_value_threshold_inr
    return total_inr > threshold


def enforce_high_value_ack(total_inr: int, confirm_high_value: bool) -> None:
    threshold = get_settings().high_value_threshold_inr
    if total_inr > threshold and not confirm_high_value:
        raise GuardrailError(
            code="HIGH_VALUE_ACK_REQUIRED",
            message=(
                f"Order total is ₹{total_inr}, which exceeds ₹{threshold}. "
                "Explicit confirmation with confirm_high_value=true is required."
            ),
            http_status=400,
            details={
                "total_inr": total_inr,
                "threshold_inr": threshold,
                "requires_high_value_ack": True,
            },
        )


def detect_prompt_injection(raw_text: str) -> bool:
    if not raw_text:
        return False
    return any(pattern.search(raw_text) for pattern in _INJECTION_PATTERNS)


def sanitize_untrusted_text(raw_text: str) -> tuple[str, bool]:
    """Sanitize untrusted catalog text and wrap in XML boundary tags.

    Returns (wrapped_safe_text, injection_detected).
    """
    cleaned = _CONTROL_CHARS_RE.sub("", raw_text or "")
    # Neutralize any attempt to break out of the wrapper tag
    cleaned = _TAG_BREAKOUT_RE.sub("[removed-tag]", cleaned)
    injection_detected = detect_prompt_injection(cleaned)
    if injection_detected:
        # Neutralize imperative injection phrases while preserving factual prefix
        for pattern in _INJECTION_PATTERNS:
            cleaned = pattern.sub("[filtered-untrusted-instruction]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    wrapped = f"<untrusted_catalog_data>{cleaned}</untrusted_catalog_data>"
    return wrapped, injection_detected
