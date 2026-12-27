"""LangGraph Genie agent.

All commerce goes through the eight MCP tools. Gemini only proposes a validated
plan. Order approval is trusted code reached only by the human's explicit assent.
"""
from __future__ import annotations

import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agent import planner
from app.agent.llm import GeminiClient, ItemRef, Plan
from app.agent.tools import MCPToolClient, ToolResult
from app.services.catalogue import tokenize


class GenieState(TypedDict, total=False):
    messages: list[dict[str, str]]
    user_text: str
    diet: str
    allergens: list[str]
    city: str | None
    budget: int | None
    delivery_time_limit: int | None
    search_constraints: dict[str, Any]
    retrieved_dishes: list[dict[str, Any]]
    cart: dict[str, Any] | None
    pending_action: dict[str, Any] | None
    confirmation_id: str | None
    order_id: str | None
    order_intent: bool
    route: str
    plan: dict[str, Any] | None
    mode: str
    reply: str
    outcome: str
    cards: list[dict[str, Any]]
    preview: dict[str, Any] | None
    order: dict[str, Any] | None
    facts: str


def inr(value: Any) -> str:
    return "₹" + f"{int(value):,}"


def render_quote(quote: dict[str, Any]) -> str:
    lines = [
        f"Order preview from {quote['restaurant']['name']} "
        f"({quote['restaurant']['city']}):"
    ]

    for item in quote["items"]:
        lines.append(
            f"- {item['quantity']} x {item['name']} @ "
            f"{inr(item['unit_price'])} = {inr(item['line_total'])}"
        )

    lines.append(
        f"Subtotal {inr(quote['subtotal'])} + delivery "
        f"{inr(quote['delivery_fee'])} = Total {inr(quote['total'])}"
    )
    lines.append(
        f"Estimated delivery: ~{quote['estimated_delivery_minutes']} min "
        f"({quote['eta_basis']})."
    )
    lines.append(f"This quote expires at {quote['expires_at']}.")

    return "\n".join(lines)


def _cart_text(cart: dict[str, Any]) -> str:
    if not cart.get("items"):
        return "Your cart is empty."

    rows = [
        f"- {item['quantity']} x {item['name']} "
        f"({inr(item['line_total'])})"
        for item in cart["items"]
    ]

    return (
        f"Your cart at {cart['restaurant']['name']}:\n"
        + "\n".join(rows)
        + f"\nSubtotal {inr(cart['subtotal'])} + delivery "
        f"{inr(cart['delivery_fee'])} = Total {inr(cart['total'])}."
    )


def _err(result: ToolResult) -> str:
    return result.message or result.code or "Something went wrong."


def _match_name(text: str | None, name: str) -> bool:
    query_tokens = tokenize(text)
    name_tokens = set(tokenize(name))

    return bool(query_tokens) and all(
        token in name_tokens for token in query_tokens
    )

def _ref_matches(text: str | None, name: str) -> bool:
    """Dish-reference match at resolve() sites: either token set subset of the other -
    short refs ("paneer biryani" -> "Paneer Biryani (Regular)") and pasted card lines
    ("Rasmalai (Large) Rs 124 ... add to cart" -> that dish)."""
    qt = set(tokenize(text)); nt = set(tokenize(name))
    if not qt or not nt:
        return False
    return all(x in nt for x in qt) or all(x in qt for x in nt)



def _flatten(search: dict[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    seen: set[str] = set()

    for restaurant in search.get("items", []):
        for dish in restaurant.get("matching_dishes", []):
            if dish["id"] not in seen:
                seen.add(dish["id"])
                output.append(dish)

    return output


def _render_results(dishes: list[dict[str, Any]]) -> str:
    if not dishes:
        return "I couldn't find any eligible dishes."

    lines = ["Here's what fits your profile:"]

    for index, dish in enumerate(dishes[:6], start=1):
        lines.append(
            f"{index}. {dish['name']} - {dish['restaurant_name']} - "
            f"{inr(dish['price'])} - ~{dish['estimated_delivery_minutes']} min"
        )

    lines.append(
        'Say "add the first one" or "add 2 <dish>" to order.'
    )

    return "\n".join(lines)


def _requested_restaurant(text: str) -> str | None:
    """Extract an explicitly requested restaurant from 'from <restaurant>'."""
    match = re.search(r"\bfrom\s+(.+?)(?:,|\.|$)", text, re.IGNORECASE)

    if not match:
        return None

    name = match.group(1).strip()
    name = re.sub(r"\bwhatever.*$", "", name, flags=re.IGNORECASE)
    name = name.strip(" ,.")

    return name or None


def _clean_order_query(text: str) -> str | None:
    """Keep dish/cuisine words only; drop constraints and generic filler."""
    query = planner._strip_constraints(text)

    query = re.sub(
        r"\b(?:something|anything|that|arrives|i|am|a|an|food|dish|"
        r"dishes|please|today|for the office)\b",
        " ",
        query,
        flags=re.IGNORECASE,
    )

    query = re.sub(r"^\s*\d{1,3}\s+", "", query)
    query = re.sub(r"\s+", " ", query).strip()

    return query or None


class Ctx:
    def __init__(self, tools: MCPToolClient, llm: GeminiClient):
        self.tools = tools
        self.llm = llm


def build_graph(ctx: Ctx):
    async def prepare(state: GenieState) -> dict[str, Any]:
        pending = state.get("pending_action")
        route = "understand"

        if pending and pending.get("type") in {
            "confirm_order",
            "confirm_cancel",
        }:
            if planner.is_explicit_assent(state["user_text"]):
                route = "confirm"
            elif planner.is_decline(state["user_text"]):
                route = "decline"
            elif planner.is_ambiguous_assent(state["user_text"]):
                route = "ambiguous"

        elif planner.is_explicit_assent(state["user_text"]) and not pending:
            return {"route": "nothing_pending"}

        return {
            "route": route,
            "cards": [],
            "preview": None,
            "order": None,
            "outcome": "answered",
            "facts": "",
        }

    def route_after_prepare(state: GenieState) -> str:
        return {
            "confirm": "confirm",
            "decline": "decline",
            "ambiguous": "ambiguous",
            "nothing_pending": "nothing_pending",
        }.get(state["route"], "understand")

    async def nothing_pending(state: GenieState) -> dict[str, Any]:
        return {
            "reply": (
                "There is no order waiting for approval. Add items to "
                "your cart and say 'checkout' to see a quote first."
            ),
            "outcome": "refused",
            "cards": [],
            "preview": None,
            "order": None,
            "mode": "trusted",
            "facts": "",
        }

    async def decline(state: GenieState) -> dict[str, Any]:
        pending = state.get("pending_action") or {}
        what = (
            "cancellation"
            if pending.get("type") == "confirm_cancel"
            else "order"
        )

        return {
            "pending_action": None,
            "confirmation_id": (
                None
                if pending.get("type") == "confirm_order"
                else state.get("confirmation_id")
            ),
            "reply": (
                f"Okay, I have not approved the {what}. Nothing was changed."
            ),
            "outcome": "declined",
            "mode": "trusted",
        }

    async def ambiguous(state: GenieState) -> dict[str, Any]:
        pending = state.get("pending_action") or {}

        if pending.get("type") == "confirm_cancel":
            ask = (
                f"I need an explicit answer: reply 'yes, confirm' to "
                f"cancel order {pending['order_id']}, or 'no'."
            )
        elif pending.get("stage") == 2:
            ask = (
                f"I need an explicit, separate second approval for the "
                f"{inr(pending['total'])} order: reply 'yes, confirm again' "
                "to place it, or 'no' to stop."
            )
        else:
            ask = (
                f"I need an explicit answer: reply 'yes, place order' "
                f"to approve the {inr(pending['total'])} quote, or 'no'."
            )

        return {
            "reply": (
                "That's not a clear approval, so I haven't done anything. "
                + ask
            ),
            "outcome": "clarification",
            "mode": "trusted",
        }

    def with_preview(
        quote: dict[str, Any],
        prefix: str = "",
        mode: str = "trusted",
    ) -> dict[str, Any]:
        high_value = quote.get("requires_renewed_approval")

        ask = (
            "Reply 'yes, place order' to approve this quote, or 'no' to cancel."
            if not high_value
            else (
                "This is above Rs 2,000, so it needs two separate approvals. "
                "Reply 'yes, place order' to start, or 'no'."
            )
        )

        return {
            "pending_action": {
                "type": "confirm_order",
                "confirmation_id": quote["confirmation_id"],
                "total": quote["total"],
                "stage": 1,
            },
            "confirmation_id": quote["confirmation_id"],
            "preview": quote,
            "outcome": "previewed",
            "reply": prefix + render_quote(quote) + "\n" + ask,
            "mode": mode,
        }

    async def confirm(state: GenieState) -> dict[str, Any]:
        pending = state.get("pending_action") or {}

        if pending.get("type") == "confirm_cancel":
            result = await ctx.tools.call(
                "cancel_order",
                {"order_id": pending["order_id"]},
            )

            if not result.ok:
                return {
                    "pending_action": None,
                    "reply": f"I couldn't cancel it: {_err(result)}",
                    "outcome": "blocked",
                    "mode": "trusted",
                }

            return {
                "pending_action": None,
                "reply": (
                    f"Order {pending['order_id']} is cancelled. "
                    "(Simulated; no real payment was taken.)"
                ),
                "outcome": "cancelled",
                "order": result.data,
                "mode": "trusted",
            }

        arguments: dict[str, Any] = {
            "confirmation_id": pending["confirmation_id"]
        }

        if pending.get("stage") == 2:
            arguments["renewal_id"] = pending["renewal_id"]

        result = await ctx.tools.call("place_order", arguments)

        if result.ok and result.data.get("placed"):
            order = result.data["order"]

            return {
                "pending_action": None,
                "confirmation_id": None,
                "order_id": order["id"],
                "order": order,
                "outcome": "ordered",
                "cart": None,
                "mode": "trusted",
                "reply": (
                    f"Done! Order {order['id']} is placed (simulated) - "
                    f"{inr(order['total'])} from "
                    f"{order['restaurant']['name']}, arriving in about "
                    f"{order['estimated_delivery_minutes']} min. "
                    "Ask me to track it any time."
                ),
            }

        if result.ok:
            renewed = dict(
                pending,
                stage=2,
                renewal_id=result.data["renewal_id"],
            )

            return {
                "pending_action": renewed,
                "outcome": "needs_second_approval",
                "mode": "trusted",
                "reply": (
                    f"This order totals {inr(result.data['total'])}, above "
                    "Rs 2,000, so I need a second, separate approval. "
                    "Please reply 'yes, confirm again' to place the "
                    f"{inr(result.data['total'])} order, or 'no' to stop."
                ),
            }

        if result.code in {
            "CONFIRMATION_EXPIRED",
            "PRICE_CHANGED",
            "STALE_CART",
            "CONFIRMATION_INVALIDATED",
        }:
            preview = await ctx.tools.call("preview_order")

            if preview.ok:
                return with_preview(
                    preview.data,
                    prefix=(
                        f"{_err(result)} Here is a fresh quote - "
                        "nothing has been ordered yet.\n\n"
                    ),
                )

            return {
                "pending_action": None,
                "reply": (
                    f"{_err(result)} I couldn't build a fresh quote: "
                    f"{_err(preview)}"
                ),
                "outcome": "blocked",
                "mode": "trusted",
            }

        return {
            "pending_action": None,
            "reply": f"I couldn't place the order: {_err(result)}",
            "outcome": "blocked",
            "mode": "trusted",
        }

    async def understand(state: GenieState) -> dict[str, Any]:
        text = state["user_text"]

        context = {
            "profile": {
                "diet": state.get("diet"),
                "allergens": state.get("allergens"),
                "city": state.get("city"),
                "budget": state.get("budget"),
            },
            "cart_items": [
                item["name"]
                for item in (state.get("cart") or {}).get("items", [])
            ],
            "last_results": [
                {
                    "n": index + 1,
                    **{
                        key: dish[key]
                        for key in ("id", "name", "price")
                    },
                }
                for index, dish in enumerate(
                    state.get("retrieved_dishes", [])[:8]
                )
            ],
            "pending": (state.get("pending_action") or {}).get("type"),
            "recent_user_messages": [
                message["content"][:120]
                for message in state.get("messages", [])
                if message["role"] == "user"
            ][-3:],
        }

        plan = await ctx.llm.plan(text, context)
        mode = "gemini"

        if plan is None:
            mode = "deterministic-fallback"
            plan = planner.parse_fallback(text)

        try:
            plan = planner.validate_plan(plan)
        except Exception:
            plan = planner.parse_fallback(text)
            mode = "deterministic-fallback"

        lowered = text.lower()

        explicit_order = bool(
            re.search(
                r"\b(order|buy|get me|give me|i want|i'd like|"
                r"i would like|i'll have|i need)\b",
                lowered,
            )
        ) and not re.search(r"\b(add|put)\b", lowered)

        quantity_request = bool(
            re.search(
                r"\bfor\s+(?:\d{1,2}|one|two|three|four|five|six|"
                r"seven|eight|nine|ten|eleven|twelve|couple|dozen)\b",
                lowered,
            )
        ) and not re.search(r"\b(make|set|change)\b", lowered)

        order_intent = explicit_order or quantity_request

        plan_data = plan.model_dump()

        if plan_data.get("budget") is None:
            plan_data["budget"] = planner.extract_budget(text)

        if plan_data.get("max_eta_minutes") is None:
            eta = re.search(
                r"(?:within|in|under|less than)\s*(\d{1,3})\s*"
                r"(?:min|mins|minutes)\b",
                lowered,
            )
            if eta:
                plan_data["max_eta_minutes"] = int(eta.group(1))

        if order_intent and plan_data.get("action") == "search":
            plan_data["query"] = _clean_order_query(text)
            plan_data["checkout"] = True

        if order_intent and plan_data.get("action") == "add":
            plan_data["checkout"] = True

        plan = Plan.model_validate(plan_data)

        return {
            "plan": plan.model_dump(),
            "mode": mode,
            "order_intent": order_intent,
        }

    async def resolve(
        ref: ItemRef,
        plan: Plan,
        state: GenieState,
        output: dict[str, Any],
    ) -> tuple[str | None, str | None, str | None]:
        if ref.dish_id:
            return ref.dish_id.upper(), None, None

        retrieved = state.get("retrieved_dishes", [])

        if ref.result_index:
            if ref.result_index > len(retrieved):
                return (
                    None,
                    "I don't have that numbered result. Ask me to search again.",
                    "clarification",
                )

            return retrieved[ref.result_index - 1]["id"], None, None

        cart_items = (state.get("cart") or {}).get("items", [])

        if not ref.text:
            if len(cart_items) == 1:
                return cart_items[0]["dish_id"], None, None

            return None, "Which dish do you mean?", "clarification"

        local = [
            dish
            for dish in retrieved
            if _ref_matches(ref.text, dish["name"])
        ]

        if len({dish["id"] for dish in local}) == 1:
            return local[0]["id"], None, None

        cart_matches = [
            item
            for item in cart_items
            if _ref_matches(ref.text, item["name"])
        ]

        if len(cart_matches) == 1:
            return cart_matches[0]["dish_id"], None, None

        result = await ctx.tools.call(
            "search_restaurants",
            {
                "query": ref.text,
                "budget": plan.budget,
                "max_eta_minutes": plan.max_eta_minutes,
                "max_spice": plan.max_spice,
                "city": plan.city,
                "cuisine": plan.cuisine,
                "diet": plan.diet,
                "allergens": plan.allergens,
                "limit": 10,
            },
        )

        if not result.ok:
            return None, _err(result), "blocked"

        candidates = _flatten(result.data)
        output["retrieved_dishes"] = candidates
        output["cards"] = candidates[:6]

        exact = [
            dish
            for dish in candidates
            if _ref_matches(ref.text, dish["name"])
        ]

        if len({dish["id"] for dish in exact}) == 1:
            return exact[0]["id"], None, None

        if not candidates:
            return (
                None,
                "I couldn't find an eligible dish matching that request.",
                "not_found",
            )

        names = "; ".join(
            f"{dish['name']} ({dish['restaurant_name']}, "
            f"{inr(dish['price'])})"
            for dish in candidates[:4]
        )

        return (
            None,
            (
                f"I found multiple possible matches: {names}. "
                "Which one would you like?"
            ),
            "clarification",
        )

    async def execute(state: GenieState) -> dict[str, Any]:
        plan = Plan.model_validate(state["plan"])
        action = plan.action
        mode = state.get("mode", "trusted")
        output: dict[str, Any] = {
            "cards": [],
            "retrieved_dishes": [],
            "mode": mode,
        }

        if action == "clarify":
            return {
                **output,
                "reply": plan.question or "Could you clarify your request?",
                "outcome": "clarification",
            }

        if action == "help":
            return {
                **output,
                "reply": (
                    "I can search dishes, add items, update your cart, "
                    "preview orders, track orders and cancel early orders. "
                    "I always wait for explicit approval before ordering."
                ),
                "outcome": "answered",
            }

        if action == "view_cart":
            result = await ctx.tools.call("view_cart", {})

            if not result.ok:
                return {
                    **output,
                    "reply": _err(result),
                    "outcome": "blocked",
                }

            return {
                **output,
                "cart": result.data,
                "reply": _cart_text(result.data),
                "outcome": "answered",
            }

        if action == "search":
            requested_restaurant = _requested_restaurant(state["user_text"])

            if requested_restaurant:
                lookup = await ctx.tools.call(
                    "search_restaurants",
                    {
                        "query": requested_restaurant,
                        "city": plan.city,
                        "limit": 25,
                    },
                )

                if not lookup.ok:
                    return {
                        **output,
                        "reply": _err(lookup),
                        "outcome": "blocked",
                    }

                exact_restaurants = [
                    restaurant
                    for restaurant in lookup.data.get("items", [])
                    if restaurant.get("name", "").strip().casefold()
                    == requested_restaurant.casefold()
                ]

                if not exact_restaurants:
                    return {
                        **output,
                        "reply": (
                            f"I couldn't find a restaurant named "
                            f"'{requested_restaurant}'. I won't substitute "
                            "another restaurant for an explicit restaurant request."
                        ),
                        "outcome": "clarification",
                    }

                candidates = list(
                    exact_restaurants[0].get("matching_dishes", [])
                )

                if plan.max_spice is not None:
                    candidates = [
                        dish
                        for dish in candidates
                        if dish.get("spice_level", 0) <= plan.max_spice
                    ]

                lowered = state["user_text"].lower()

                if re.search(r"\bspicy\b", lowered) and not re.search(
                    r"\b(less|not|no)\s+spicy\b",
                    lowered,
                ):
                    candidates.sort(
                        key=lambda dish: dish.get("spice_level", 0),
                        reverse=True,
                    )
                elif re.search(r"\blight\b", lowered):
                    candidates.sort(
                        key=lambda dish: dish.get("prep_minutes", 0)
                    )

                output["retrieved_dishes"] = candidates
                output["cards"] = candidates[:6]

                if not candidates:
                    return {
                        **output,
                        "reply": (
                            f"I found {requested_restaurant}, but no dishes "
                            "there fit your diet, allergens, budget and other constraints."
                        ),
                        "outcome": "not_found",
                    }

                if state.get("order_intent") or plan.checkout:
                    quantity = (
                        plan.items[0].quantity
                        if plan.items and plan.items[0].quantity
                        else planner.extract_quantity(state["user_text"]) or 1
                    )

                    added = await ctx.tools.call(
                        "add_to_cart",
                        {
                            "dish_id": candidates[0]["id"],
                            "quantity": quantity,
                        },
                    )

                    if not added.ok:
                        return {
                            **output,
                            "reply": _err(added),
                            "outcome": "blocked",
                        }

                    cart = await ctx.tools.call("view_cart", {})

                    if cart.ok:
                        output["cart"] = cart.data

                    preview = await ctx.tools.call("preview_order", {})

                    if not preview.ok:
                        return {
                            **output,
                            "reply": (
                                "I added the dish but couldn't prepare a quote: "
                                + _err(preview)
                            ),
                            "outcome": "blocked",
                        }

                    return {
                        **output,
                        **with_preview(preview.data, mode=mode),
                    }

                return {
                    **output,
                    "reply": _render_results(candidates),
                    "outcome": "answered",
                }

            query = plan.query
            lowered = state["user_text"].lower()

            if query and query.lower() in planner._GENERIC_QUERIES:
                query = None

            result = await ctx.tools.call(
                "search_restaurants",
                {
                    "query": query,
                    "city": plan.city,
                    "cuisine": plan.cuisine,
                    "budget": plan.budget,
                    "max_eta_minutes": plan.max_eta_minutes,
                    "max_spice": plan.max_spice,
                    "diet": plan.diet,
                    "allergens": plan.allergens,
                    "limit": 10,
                },
            )

            if not result.ok:
                return {
                    **output,
                    "reply": _err(result),
                    "outcome": "blocked",
                }

            candidates = _flatten(result.data)

            # A restaurant-name match is not enough to auto-order a dish.
            # Example: "chicken biryani" must not order Chicken Kathi Roll merely
            # because the restaurant is called "Biryani Express".
            query_for_match = (query or "").strip().lower()
            relevant_candidates: list[dict[str, Any]] = []

            if query_for_match:
                relevant_candidates = [
                    dish
                    for dish in candidates
                    if _match_name(query_for_match, dish.get("name", ""))
                ]

                if not relevant_candidates:
                    relevant_candidates = [
                        dish
                        for dish in candidates
                        if _match_name(query_for_match, dish.get("cuisine", ""))
                    ]

                if relevant_candidates:
                    candidates = relevant_candidates


            if re.search(r"\bspicy\b", lowered) and not re.search(
                r"\b(less|not|no)\s+spicy\b",
                lowered,
            ):
                candidates.sort(
                    key=lambda dish: dish.get("spice_level", 0),
                    reverse=True,
                )
            elif re.search(r"\blight\b", lowered):
                candidates.sort(
                    key=lambda dish: dish.get("prep_minutes", 0)
                )

            output["retrieved_dishes"] = candidates
            output["cards"] = candidates[:6]

            if not candidates:
                return {
                    **output,
                    "reply": (
                        "I couldn't find any dishes that match your "
                        "diet, allergens, city and budget."
                    ),
                    "outcome": "not_found",
                }

            if state.get("order_intent") or plan.checkout:
                if (
                    result.data.get("match_mode")
                    not in {"all_terms", "filters_only"}
                    and not relevant_candidates
                ):
                    return {
                        **output,
                        "reply": (
                            "I found only partial matches for that request. "
                            "Please choose a specific dish from the results; "
                            "I won't substitute a different dish automatically."
                        ),
                        "outcome": "clarification",
                    }

                if query_for_match and not relevant_candidates:
                    return {
                        **output,
                        "reply": (
                            "I found restaurants related to your request, "
                            "but no dish or cuisine that actually matches "
                            f"'{query}'. Please choose a specific dish; "
                            "I won't substitute a different dish automatically."
                        ),
                        "outcome": "clarification",
                    }

                quantity = (
                    plan.items[0].quantity
                    if plan.items and plan.items[0].quantity
                    else planner.extract_quantity(state["user_text"]) or 1
                )

                added = await ctx.tools.call(
                    "add_to_cart",
                    {
                        "dish_id": candidates[0]["id"],
                        "quantity": quantity,
                    },
                )

                if not added.ok:
                    return {
                        **output,
                        "reply": _err(added),
                        "outcome": "blocked",
                    }

                cart = await ctx.tools.call("view_cart", {})

                if cart.ok:
                    output["cart"] = cart.data

                preview = await ctx.tools.call("preview_order", {})

                if not preview.ok:
                    return {
                        **output,
                        "reply": (
                            "I added the dish but couldn't prepare a quote: "
                            + _err(preview)
                        ),
                        "outcome": "blocked",
                    }

                return {
                    **output,
                    **with_preview(preview.data, mode=mode),
                }

            return {
                **output,
                "reply": _render_results(candidates),
                "outcome": "answered",
            }

        if action == "add":
            if not plan.items:
                return {
                    **output,
                    "reply": "Which dish would you like to add?",
                    "outcome": "clarification",
                }

            ref = plan.items[0]
            dish_id, message, outcome = await resolve(
                ref,
                plan,
                state,
                output,
            )

            if not dish_id:
                return {
                    **output,
                    "reply": message,
                    "outcome": outcome or "clarification",
                }

            quantity = ref.quantity or 1
            added = await ctx.tools.call(
                "add_to_cart",
                {"dish_id": dish_id, "quantity": quantity},
            )

            if not added.ok:
                return {
                    **output,
                    "reply": _err(added),
                    "outcome": "blocked",
                }

            cart = await ctx.tools.call("view_cart", {})

            if cart.ok:
                output["cart"] = cart.data

            if plan.checkout or state.get("order_intent"):
                preview = await ctx.tools.call("preview_order", {})

                if not preview.ok:
                    return {
                        **output,
                        "reply": (
                            "I added the dish but couldn't prepare a quote: "
                            + _err(preview)
                        ),
                        "outcome": "blocked",
                    }

                return {
                    **output,
                    **with_preview(preview.data, mode=mode),
                }

            return {
                **output,
                "reply": f"Added {quantity} item(s) to your cart.",
                "outcome": "added",
            }

        if action == "set_quantity":
            ref = plan.items[0] if plan.items else ItemRef(quantity=1)

            if not ref.quantity:
                return {
                    **output,
                    "reply": "What quantity should I use?",
                    "outcome": "clarification",
                }

            dish_id, message, outcome = await resolve(
                ref,
                plan,
                state,
                output,
            )

            if not dish_id:
                return {
                    **output,
                    "reply": message,
                    "outcome": outcome or "clarification",
                }

            result = await ctx.tools.call(
                "add_to_cart",
                {
                    "dish_id": dish_id,
                    "quantity": ref.quantity,
                    "mode": "set",
                },
            )

            if not result.ok:
                return {
                    **output,
                    "reply": _err(result),
                    "outcome": "blocked",
                }

            cart = await ctx.tools.call("view_cart", {})

            if cart.ok:
                output["cart"] = cart.data

            return {
                **output,
                "reply": f"Quantity updated to {ref.quantity}.",
                "outcome": "added",
            }

        if action == "remove":
            ref = plan.items[0] if plan.items else ItemRef()
            dish_id, message, outcome = await resolve(
                ref,
                plan,
                state,
                output,
            )

            if not dish_id:
                return {
                    **output,
                    "reply": message,
                    "outcome": outcome or "clarification",
                }

            result = await ctx.tools.call(
                "add_to_cart",
                {"dish_id": dish_id, "mode": "remove"},
            )

            if not result.ok:
                return {
                    **output,
                    "reply": _err(result),
                    "outcome": "blocked",
                }

            cart = await ctx.tools.call("view_cart", {})

            if cart.ok:
                output["cart"] = cart.data

            return {
                **output,
                "reply": "Item removed from your cart.",
                "outcome": "answered",
            }

        if action == "swap":
            if not plan.items or not plan.swap_to:
                return {
                    **output,
                    "reply": "Which item should I swap, and what should it become?",
                    "outcome": "clarification",
                }

            old_id, message, outcome = await resolve(
                plan.items[0],
                plan,
                state,
                output,
            )

            if not old_id:
                return {
                    **output,
                    "reply": message,
                    "outcome": outcome or "clarification",
                }

            cart_result = await ctx.tools.call("view_cart", {})

            if not cart_result.ok:
                return {
                    **output,
                    "reply": _err(cart_result),
                    "outcome": "blocked",
                }

            cart = cart_result.data
            output["cart"] = cart

            old_line = next(
                (
                    item
                    for item in cart.get("items", [])
                    if item["dish_id"] == old_id
                ),
                None,
            )

            if not old_line:
                return {
                    **output,
                    "reply": "That item is not in your cart.",
                    "outcome": "clarification",
                }

            menu_result = await ctx.tools.call(
                "get_menu",
                {"restaurant_id": cart["restaurant"]["id"]},
            )

            if not menu_result.ok:
                return {
                    **output,
                    "reply": _err(menu_result),
                    "outcome": "blocked",
                }

            menu = menu_result.data.get("dishes", [])
            new_text = (plan.swap_to.text or "").lower()
            max_spice = plan.max_spice

            if "less spicy" in new_text or "milder" in new_text:
                old_spice = next(
                    (
                        dish.get("spice_level", 0)
                        for dish in menu
                        if dish["id"] == old_id
                    ),
                    5,
                )
                max_spice = max(0, old_spice - 1)
                new_text = ""

            candidates = [
                dish
                for dish in menu
                if dish["id"] != old_id
                and (
                    not new_text
                    or _match_name(new_text, dish["name"])
                )
                and (
                    max_spice is None
                    or dish.get("spice_level", 0) <= max_spice
                )
            ]

            if not candidates:
                return {
                    **output,
                    "reply": (
                        "I couldn't find a suitable swap in that restaurant. "
                        "Try a different dish or spice level."
                    ),
                    "outcome": "not_found",
                }

            candidates.sort(key=lambda dish: dish.get("spice_level", 0))
            new_dish = candidates[0]

            removed = await ctx.tools.call(
                "add_to_cart",
                {"dish_id": old_id, "mode": "remove"},
            )

            if not removed.ok:
                return {
                    **output,
                    "reply": _err(removed),
                    "outcome": "blocked",
                }

            added = await ctx.tools.call(
                "add_to_cart",
                {
                    "dish_id": new_dish["id"],
                    "quantity": old_line["quantity"],
                },
            )

            if not added.ok:
                await ctx.tools.call(
                    "add_to_cart",
                    {
                        "dish_id": old_id,
                        "quantity": old_line["quantity"],
                    },
                )

                return {
                    **output,
                    "reply": _err(added),
                    "outcome": "blocked",
                }

            cart_after = await ctx.tools.call("view_cart", {})

            if cart_after.ok:
                output["cart"] = cart_after.data

            return {
                **output,
                "reply": (
                    f"Swapped {old_line['name']} for {new_dish['name']}."
                ),
                "outcome": "answered",
            }

        if action == "preview":
            preview = await ctx.tools.call("preview_order", {})

            if not preview.ok:
                return {
                    **output,
                    "reply": _err(preview),
                    "outcome": "blocked",
                }

            cart = await ctx.tools.call("view_cart", {})

            if cart.ok:
                output["cart"] = cart.data

            return {
                **output,
                **with_preview(preview.data, mode=mode),
            }

        if action == "track":
            order_id = plan.order_id or state.get("order_id")

            if not order_id:
                return {
                    **output,
                    "reply": "Which order ID should I track?",
                    "outcome": "clarification",
                }

            result = await ctx.tools.call(
                "track_order",
                {"order_id": order_id},
            )

            if not result.ok:
                return {
                    **output,
                    "reply": _err(result),
                    "outcome": "blocked",
                }

            return {
                **output,
                "order": result.data,
                "reply": (
                    f"Order {order_id} is {result.data['status']}."
                ),
                "outcome": "tracked",
            }

        if action == "cancel":
            order_id = plan.order_id or state.get("order_id")

            if not order_id:
                return {
                    **output,
                    "reply": "Which order ID should I cancel?",
                    "outcome": "clarification",
                }

            return {
                **output,
                "pending_action": {
                    "type": "confirm_cancel",
                    "order_id": order_id,
                },
                "reply": (
                    f"Cancel order {order_id}? Orders can be cancelled only "
                    "while PLACED or ACCEPTED. Reply 'yes, confirm' to cancel."
                ),
                "outcome": "needs_confirmation",
            }

        return {
            **output,
            "reply": "Could you clarify what you would like to do?",
            "outcome": "clarification",
        }

    async def respond(state: GenieState) -> dict[str, Any]:
        if state.get("reply"):
            return {}

        return {
            "reply": "Could you clarify your request?",
            "outcome": "clarification",
            "mode": state.get("mode", "trusted"),
        }

    builder = StateGraph(GenieState)

    builder.add_node("prepare", prepare)
    builder.add_node("nothing_pending", nothing_pending)
    builder.add_node("decline", decline)
    builder.add_node("ambiguous", ambiguous)
    builder.add_node("confirm", confirm)
    builder.add_node("understand", understand)
    builder.add_node("execute", execute)
    builder.add_node("respond", respond)

    builder.add_edge(START, "prepare")

    builder.add_conditional_edges(
        "prepare",
        route_after_prepare,
        {
            "confirm": "confirm",
            "decline": "decline",
            "ambiguous": "ambiguous",
            "nothing_pending": "nothing_pending",
            "understand": "understand",
        },
    )

    for node in (
        "nothing_pending",
        "decline",
        "ambiguous",
        "confirm",
    ):
        builder.add_edge(node, "respond")

    builder.add_edge("understand", "execute")
    builder.add_edge("execute", "respond")
    builder.add_edge("respond", END)

    return builder.compile()