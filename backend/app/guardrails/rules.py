"""Backend guardrails: diet, allergen and constraint evaluation (pure functions).

These rules are the single source of truth for eligibility. They are applied by
the commerce layer to discovery, menus, add/update, preview and final placement.
Retrieval (vectors) is never used to establish safety.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from app.core.errors import CommerceError

CANONICAL_ALLERGENS = ("peanut", "dairy", "gluten", "soy", "egg", "tree_nut", "shellfish")
DIETS = ("veg", "jain", "eggetarian", "nonveg")
VEG_TYPES = ("veg", "egg", "nonveg")

# alias -> canonical labels (a broad alias such as "nuts" maps to every plausible label: fail safe)
_ALLERGEN_ALIASES: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut",), "peanuts": ("peanut",), "groundnut": ("peanut",), "groundnuts": ("peanut",),
    "dairy": ("dairy",), "milk": ("dairy",), "lactose": ("dairy",),
    "gluten": ("gluten",), "wheat": ("gluten",),
    "soy": ("soy",), "soya": ("soy",), "soybean": ("soy",), "soybeans": ("soy",),
    "egg": ("egg",), "eggs": ("egg",),
    "tree_nut": ("tree_nut",), "tree_nuts": ("tree_nut",), "treenut": ("tree_nut",), "treenuts": ("tree_nut",),
    "shellfish": ("shellfish",), "shrimp": ("shellfish",), "prawn": ("shellfish",), "prawns": ("shellfish",),
    "nut": ("peanut", "tree_nut"), "nuts": ("peanut", "tree_nut"),
}

_DIET_ALIASES = {
    "veg": "veg", "vegetarian": "veg", "veg_only": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian", "egg": "eggetarian", "eggitarian": "eggetarian",
    "nonveg": "nonveg", "non_veg": "nonveg", "non-veg": "nonveg", "nonvegetarian": "nonveg", "non_vegetarian": "nonveg",
    "none": "nonveg",
}
_DIET_STRICTNESS = {"jain": 3, "veg": 2, "eggetarian": 1, "nonveg": 0}
_DIET_ALLOWED_TYPES = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}}


class UnreliableAllergenData(ValueError):
    pass


def _key(s: str) -> str:
    return re.sub(r"[\s\-]+", "_", s.strip().lower())


def normalize_allergen(value: Any) -> tuple[str, ...]:
    """Normalise one user/catalogue allergen label; raise ValueError if unknown."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("allergen labels must be non-empty strings")
    k = _key(value)
    if k in _ALLERGEN_ALIASES:
        return _ALLERGEN_ALIASES[k]
    raise ValueError(f"unsupported allergen '{value}'. Supported: {', '.join(CANONICAL_ALLERGENS)}")


def normalize_user_allergens(values: Iterable[Any] | None) -> list[str]:
    """Validate a *user* allergen list. Unknown labels are rejected, never ignored."""
    if values is None:
        return []
    if isinstance(values, str) or not isinstance(values, (list, tuple, set)):
        raise CommerceError("INVALID_ALLERGENS", "allergens must be a list of strings", 422)
    out: list[str] = []
    for v in values:
        try:
            for c in normalize_allergen(v):
                if c not in out:
                    out.append(c)
        except ValueError as e:
            raise CommerceError("INVALID_ALLERGENS", str(e), 422) from None
    return sorted(out)


def normalize_diet(value: Any) -> str:
    if not isinstance(value, str) or _key(value).replace("_", "") not in {k.replace("_", "") for k in _DIET_ALIASES}:
        raise CommerceError("INVALID_DIET", f"diet must be one of {', '.join(DIETS)}", 422)
    k = _key(value)
    if k in _DIET_ALIASES:
        return _DIET_ALIASES[k]
    return _DIET_ALIASES[k.replace("_", "")]


def stricter_diet(a: str, b: str | None) -> str:
    if not b:
        return a
    return a if _DIET_STRICTNESS[a] >= _DIET_STRICTNESS[b] else b


def dish_allergen_set(declared: Any, data_ok: bool = True) -> set[str]:
    """Return canonical allergens for a dish or raise UnreliableAllergenData.

    ``[]`` is a valid explicit-empty declaration. ``None``/non-list/unknown labels
    mean the safety data is unknown or malformed and must never be treated as empty.
    """
    if not data_ok or declared is None or not isinstance(declared, (list, tuple)):
        raise UnreliableAllergenData("allergen data missing or malformed")
    out: set[str] = set()
    for item in declared:
        try:
            out.update(normalize_allergen(item))
        except ValueError:
            raise UnreliableAllergenData(f"unrecognised allergen label {item!r}") from None
    return out


@dataclass
class Constraints:
    """Effective constraints = saved profile tightened by request-level extras."""

    diet: str = "nonveg"
    allergens: list[str] = field(default_factory=list)
    city: str | None = None
    budget: int | None = None  # includes delivery fee
    max_spice: int | None = None
    min_spice: int | None = None
    max_eta_minutes: int | None = None


@dataclass
class Verdict:
    ok: bool
    code: str | None = None
    reason: str | None = None


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if veg_type not in _DIET_ALLOWED_TYPES["nonveg"]:
        return False  # unknown veg_type: fail closed
    if veg_type not in _DIET_ALLOWED_TYPES[diet]:
        return False
    if diet == "jain" and not jain_friendly:
        return False
    return True


def evaluate_dish(dish: Any, restaurant: Any, c: Constraints, *, check_budget_single: bool = False, fee: int = 0) -> Verdict:
    """Decide whether a single dish is acceptable under constraints (no quantities)."""
    if c.city and restaurant.city.strip().lower() != c.city.strip().lower():
        return Verdict(False, "CITY_MISMATCH", f"{restaurant.name} is in {restaurant.city}, not {c.city}")
    if not restaurant.is_open:
        return Verdict(False, "RESTAURANT_CLOSED", f"{restaurant.name} is closed")
    if not dish.is_available:
        return Verdict(False, "DISH_UNAVAILABLE", f"{dish.name} is unavailable")
    if not diet_allows(c.diet, dish.veg_type, bool(dish.jain_friendly)):
        return Verdict(False, "DIET_VIOLATION", f"{dish.name} does not meet the {c.diet} diet")
    if c.allergens:
        try:
            present = dish_allergen_set(dish.allergens, getattr(dish, "allergen_data_ok", True))
        except UnreliableAllergenData:
            return Verdict(False, "ALLERGEN_DATA_UNRELIABLE", f"Allergen data for {dish.name} is missing or unreliable")
        hit = sorted(present.intersection(c.allergens))
        if hit:
            return Verdict(False, "ALLERGEN_CONFLICT", f"{dish.name} contains {', '.join(hit)}")
    if c.max_spice is not None and dish.spice_level > c.max_spice:
        return Verdict(False, "SPICE_LIMIT", f"{dish.name} is spicier than level {c.max_spice}")
    if c.min_spice is not None and dish.spice_level < c.min_spice:
        return Verdict(False, "SPICE_LIMIT", f"{dish.name} is milder than level {c.min_spice}")
    if check_budget_single and c.budget is not None and dish.price + fee > c.budget:
        return Verdict(False, "BUDGET_EXCEEDED", f"{dish.name} (₹{dish.price} + ₹{fee} fee) exceeds the ₹{c.budget} budget")
    return Verdict(True)
