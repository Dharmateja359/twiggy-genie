"""Trusted intent handling: assent detection, plan validation and deterministic fallback."""
from __future__ import annotations

import re

from app.agent.llm import ItemRef, Plan
from app.guardrails import rules

NUMBER_WORDS = {
    word: number
    for number, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}
NUMBER_WORDS.update(
    {
        "a": 1,
        "an": 1,
        "single": 1,
        "couple": 2,
        "dozen": 12,
    }
)

_ASSENT_RE = re.compile(
    r"^(?:(?:yes|yep|yeah|y|i)\s+)?"
    r"(?:(?:i\s+)?(?:confirm|confirmed|approve|approved)|"
    r"(?:please\s+)?(?:place|confirm|approve))"
    r"(?:\s+(?:the|my|this|that|it))*"
    r"(?:\s+(?:order|quote))?"
    r"(?:\s+again)?(?:\s+please)?$"
    r"|^(?:yes|yep|yeah|y)(?:\s+please)?$"
    r"|^confirm$",
    re.IGNORECASE,
)

_DECLINE = {
    "no",
    "n",
    "nope",
    "nah",
    "stop",
    "cancel",
    "never mind",
    "nevermind",
    "not now",
    "don't",
    "dont",
    "no thanks",
    "no thank you",
    "abort",
    "do not place it",
    "don't place it",
    "no, cancel",
    "no cancel",
}

_ORDER_ID = re.compile(r"\bORD-[0-9A-F]{6,12}\b", re.IGNORECASE)
_DISH_ID = re.compile(r"\b([A-Z]{1,2}D?\d{2,4})\b")

_BUDGET = re.compile(
    r"(?:under|below|within|less than|upto|up to|max(?:imum)?|budget(?: of)?)"
    r"\s*(?:rs\.?|inr|\u20b9)?\s*(\d{2,5})\s*"
    r"(?:rs|inr|rupees|\u20b9)?\s*(?:budget)?",
    re.IGNORECASE,
)

_BUDGET2 = re.compile(
    r"(?:\u20b9|rs\.?\s?|inr\s?)(\d{2,5})\b"
    r"|\b(\d{2,5})\s*(?:rs|inr|rupees)\b"
    r"|(?:\u20b9|rs\.?\s?)?(\d{2,5})\s*budget",
    re.IGNORECASE,
)

_ETA = re.compile(
    r"(?:within|in|under|less than)\s*(\d{1,3})\s*"
    r"(?:min|mins|minutes)\b",
    re.IGNORECASE,
)

_CITIES = [
    "bengaluru",
    "bangalore",
    "mumbai",
    "delhi",
    "hyderabad",
    "chennai",
    "pune",
    "kolkata",
    "ahmedabad",
    "jaipur",
]

_FILLER = (
    r"\b(please|can you|could you|i want|i'd like|i would like|i need|"
    r"i'll have|get me|give me|order|add|buy|want|to my cart|to the cart|"
    r"to cart|into my cart|in my cart|in cart|find me|find|show me|show|"
    r"search for|looking for|suggest|recommend|some|any)\b"
)

_GENERIC_QUERIES = {
    "",
    "food",
    "something",
    "anything",
    "it",
    "that",
    "this",
    "nice",
    "something nice",
    "spicy",
    "light",
    "lunch",
    "dinner",
    "breakfast",
    "light lunch",
    "jain lunch",
    "vegetarian dinner",
}

_ALLERGEN_PHRASES = [
    "peanut",
    "peanuts",
    "tree nut",
    "tree nuts",
    "dairy",
    "gluten",
    "soy",
    "egg",
    "eggs",
    "shellfish",
    "nuts",
]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower().strip(" .!?")).strip()


def is_explicit_assent(text: str) -> bool:
    """Only unambiguous human approval is accepted."""
    cleaned = re.sub(r"[^a-z' ]+", " ", _clean(text))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if len(cleaned) > 60 or "?" in text:
        return False

    return bool(_ASSENT_RE.match(cleaned))


def is_decline(text: str) -> bool:
    return _clean(text) in _DECLINE


def is_ambiguous_assent(text: str) -> bool:
    cleaned = _clean(text)

    if re.match(
        r"^(ok|okay|k|sure|fine|alright|sounds good|go ahead|maybe|"
        r"i guess|hmm+|why not|do it|cool|yes but.*|yeah but.*|"
        r"yes and.*)$",
        cleaned,
    ):
        return True

    return (
        cleaned.startswith(("yes", "yeah"))
        and not is_explicit_assent(text)
        and len(cleaned) < 40
        and "add" not in cleaned
    )


def num(token: str) -> int | None:
    token = token.lower()

    if token.isdigit():
        return int(token)

    return NUMBER_WORDS.get(token)


def extract_order_id(text: str) -> str | None:
    match = _ORDER_ID.search(text)
    return match.group(0).upper() if match else None


def extract_budget(text: str) -> int | None:
    match = _BUDGET.search(text) or _BUDGET2.search(text)

    if not match:
        return None

    return int(next(group for group in match.groups() if group))


def extract_quantity(text: str) -> int | None:
    """Extract quantity without confusing budget or ETA numbers."""
    lowered = text.lower()

    match = re.search(
        r"\bfor\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|"
        r"nine|ten|eleven|twelve|couple|dozen)\b",
        lowered,
    )

    if match:
        return num(match.group(1))

    match = re.match(
        r"^\s*(?:add\s+|order\s+)?"
        r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|"
        r"eleven|twelve|couple|dozen)\s+(?:x\s*)?(.+)$",
        lowered,
    )

    if match:
        return num(match.group(1))

    match = re.search(
        r"\b(?:make|set|change)\b.*\b(?:to|=)\s*"
        r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b",
        lowered,
    )

    if match:
        return num(match.group(1))

    return None


def _extract_allergens(text: str) -> list[str]:
    lowered = text.lower()
    found: set[str] = set()

    for phrase in _ALLERGEN_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", lowered):
            found.add(phrase)

    if not found:
        return []

    try:
        return rules.normalize_user_allergens(sorted(found))
    except Exception:
        return []


def _strip_constraints(text: str) -> str:
    value = _BUDGET.sub(" ", text)
    value = _BUDGET2.sub(" ", value)
    value = _ETA.sub(" ", value)

    for city in _CITIES:
        value = re.sub(
            rf"\b(in|at|from|near)\s+{city}\b",
            " ",
            value,
            flags=re.IGNORECASE,
        )

    value = re.sub(
        r"\b(?:without|no|avoid|allergic to|i am allergic to|"
        r"i'm allergic to)\s+"
        r"(?:peanuts?|tree nuts?|dairy|gluten|soy|eggs?|shellfish|nuts?)\b",
        " ",
        value,
        flags=re.IGNORECASE,
    )

    value = re.sub(
        r"\bfor\s+(?:\d{1,2}|one|two|three|four|five|six|seven|"
        r"eight|nine|ten|eleven|twelve|couple|dozen)\b",
        " ",
        value,
        flags=re.IGNORECASE,
    )

    value = re.sub(
        r"\b(budget|vegetarian|veg|jain|vegan|non-veg|nonveg|mild|"
        r"spicy|light|lunch|dinner|breakfast)\b",
        " ",
        value,
        flags=re.IGNORECASE,
    )

    value = re.sub(_FILLER, " ", value, flags=re.IGNORECASE)
    value = re.sub(r"[^\w\s'-]", " ", value)

    return re.sub(r"\s+", " ", value).strip()


def extract_city(text: str) -> str | None:
    for city in _CITIES:
        if re.search(
            rf"\b(in|at|from|near)\s+{city}\b",
            text,
            re.IGNORECASE,
        ):
            return {"bangalore": "Bengaluru"}.get(city, city.title())

    return None


def parse_fallback(text: str) -> Plan:
    """Deterministic parser. Ambiguous input produces one clarifying question."""
    original = text.strip()
    lowered = original.lower()

    base: dict = {
        "budget": extract_budget(original),
        "city": extract_city(original),
    }

    allergens = _extract_allergens(original)
    if allergens:
        base["allergens"] = allergens

    eta_match = _ETA.search(original)
    if eta_match:
        base["max_eta_minutes"] = int(eta_match.group(1))

    if re.search(r"\bmild\b|\bnot spicy\b|\bno spice\b|\bless spicy\b", lowered):
        base["max_spice"] = 2

    order_id = extract_order_id(original)

    if re.search(r"\bcancel\b", lowered) and (
        order_id or re.search(r"\border\b", lowered)
    ):
        return Plan(action="cancel", order_id=order_id)

    if (
        re.search(
            r"\b(track|where is|where's|status of|status)\b",
            lowered,
        )
        or order_id
        and not re.search(r"\badd\b", lowered)
    ):
        return Plan(action="track", order_id=order_id)

    if re.search(r"\b(swap|replace|instead of)\b", lowered):
        match = re.search(
            r"(?:swap|replace)\s+(?:the\s+)?(.+?)\s+"
            r"(?:with|for|by|to)\s+(?:the\s+)?(.+)",
            lowered,
        )

        if not match:
            match = re.search(r"(.+?)\s+instead of\s+(.+)", lowered)

        if match:
            if "instead of" in lowered:
                old_text, new_text = match.group(2), match.group(1)
            else:
                old_text, new_text = match.group(1), match.group(2)

            return Plan(
                action="swap",
                items=[
                    ItemRef(
                        text=_strip_constraints(old_text) or old_text
                    )
                ],
                swap_to=ItemRef(
                    text=_strip_constraints(new_text) or new_text
                ),
                **base,
            )

        return Plan(
            action="clarify",
            question="Which item should I swap, and what should it become?",
        )

    if re.search(r"\b(remove|delete|drop|take out)\b", lowered):
        item = _strip_constraints(
            re.sub(
                r"\b(remove|delete|drop|take out|from (my )?cart)\b",
                " ",
                lowered,
            )
        )

        if item:
            return Plan(
                action="remove",
                items=[ItemRef(text=item)],
                **base,
            )

        return Plan(
            action="clarify",
            question="Which item should I remove from your cart?",
        )

    if re.search(
        r"\b(checkout|check out|preview|order summary|"
        r"place (the |my )?order|that'?s all|pay|proceed)\b",
        lowered,
    ):
        return Plan(action="preview", **base)

    if re.search(r"\b(cart|basket)\b", lowered) and not re.search(
        r"\b(add|put)\b",
        lowered,
    ):
        return Plan(action="view_cart")

    if re.search(r"\b(make it|make that|set quantity|change quantity)\b", lowered):
        quantity = extract_quantity(original)

        if quantity:
            return Plan(
                action="set_quantity",
                items=[ItemRef(quantity=quantity)],
            )

    bare = re.fullmatch(
        r"\s*(?:i(?:'ll| will) (?:take|have) )?"
        r"(?:the\s+|option\s+|number\s+|no\.?\s*|#)?"
        r"(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|[1-9])"
        r"(?:\s+one)?\s*[.!]?",
        lowered,
    )

    if bare:
        word = bare.group(1)
        index = {
            "first": 1,
            "1st": 1,
            "second": 2,
            "2nd": 2,
            "third": 3,
            "3rd": 3,
            "fourth": 4,
            "4th": 4,
            "fifth": 5,
            "5th": 5,
        }.get(word) or int(word)

        return Plan(
            action="add",
            items=[ItemRef(result_index=index)],
            **base,
        )

    if _clean(lowered) in {
        "something nice",
        "anything",
        "something",
        "whatever",
        "surprise me",
        "food",
    }:
        return Plan(
            action="clarify",
            question="What type of cuisine or dish would you like?",
        )

    order_intent = bool(
        re.search(
            r"\b(order|buy|get me|give me|i want|i'd like|"
            r"i would like|i'll have|i need)\b",
            lowered,
        )
    ) and not re.search(r"\b(add|put)\b", lowered)

    if re.search(
        r"\b(add|order|get me|give me|i want|i'd like|i'll have|"
        r"buy|i need|put)\b",
        lowered,
    ) and not re.search(
        r"\b(what|which|show|suggest|recommend|options)\b",
        lowered,
    ):
        quantity = extract_quantity(original)

        ordinal = re.search(
            r"\b(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\b"
            r"(?: one)?",
            lowered,
        )

        if ordinal:
            index = {
                "first": 1,
                "1st": 1,
                "second": 2,
                "2nd": 2,
                "third": 3,
                "3rd": 3,
                "fourth": 4,
                "4th": 4,
                "fifth": 5,
                "5th": 5,
            }[ordinal.group(1)]

            return Plan(
                action="add",
                items=[
                    ItemRef(
                        result_index=index,
                        quantity=quantity,
                    )
                ],
                checkout=order_intent,
                **base,
            )

        dish_id = None
        for token in _DISH_ID.findall(original.upper()):
            if re.fullmatch(r"[A-Z]{1,2}D?\d{2,4}", token):
                dish_id = token

        if dish_id:
            return Plan(
                action="add",
                items=[
                    ItemRef(
                        dish_id=dish_id,
                        quantity=quantity,
                    )
                ],
                checkout=order_intent,
                **base,
            )

        phrase = _strip_constraints(lowered)
        phrase = re.sub(
            r"^(?:\d{1,3}|one|two|three|four|five|six|seven|eight|"
            r"nine|ten|eleven|twelve|couple|dozen)\b\s*(?:x\s*)?",
            "",
            phrase,
        ).strip()
        phrase = re.sub(r"^(?:of|the)\s+", "", phrase)

        if not phrase or phrase in _GENERIC_QUERIES:
            if order_intent:
                return Plan(
                    action="search",
                    query=None,
                    checkout=True,
                    **base,
                )

            return Plan(
                action="clarify",
                question="What would you like to order? Tell me a dish or cuisine.",
            )

        return Plan(
            action="add",
            items=[ItemRef(text=phrase, quantity=quantity)],
            checkout=order_intent,
            **base,
        )

    if re.search(r"^(hi|hello|hey|help|what can you do)\b", lowered):
        return Plan(action="help")

    query = _strip_constraints(lowered)
    query = re.sub(
        r"\b(what|which|is|are|there|do|you|have|options|menu|dishes|"
        r"restaurants?|places?|food|eat|hungry|something|like|me|the|a)\b",
        " ",
        query,
    )
    query = re.sub(r"\s+", " ", query).strip()

    if not query and not base.get("budget") and not base.get("max_eta_minutes"):
        return Plan(
            action="clarify",
            question="What are you in the mood for? A dish, cuisine, or budget works.",
        )

    return Plan(action="search", query=query or None, **base)


def validate_plan(plan: Plan) -> Plan:
    """Validate model output. Unsafe values are dropped, never widened."""
    data = plan.model_dump()

    if data.get("diet"):
        try:
            data["diet"] = rules.normalize_diet(data["diet"])
        except Exception:
            data["diet"] = None

    if data.get("allergens"):
        try:
            data["allergens"] = rules.normalize_user_allergens(
                data["allergens"]
            )
        except Exception:
            data["allergens"] = None

    if data.get("order_id") and not _ORDER_ID.fullmatch(
        data["order_id"].strip()
    ):
        data["order_id"] = None

    for item in data.get("items", []):
        if item.get("dish_id") and not re.fullmatch(
            r"[A-Za-z]{1,2}\d{2,4}",
            item["dish_id"].strip(),
        ):
            item["dish_id"] = None

    return Plan.model_validate(data)