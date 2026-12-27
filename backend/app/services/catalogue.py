"""Catalogue discovery: restaurants, menus, dish search. Every read applies the
authenticated user's guardrails (diet, allergens, city, budget) - strictest wins.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthError, CommerceError, NotFound
from app.database.models import Dish, Restaurant, User, UserProfile
from app.guardrails import rules
from app.guardrails.injection import safe_display_text, sanitize_structured_label
from app.services import geo

_STOP = {
    "a", "an", "the", "some", "for", "in", "under", "with", "me", "i", "want", "need", "please", "to", "of",
    "and", "or", "get", "order", "find", "show", "give", "something", "any", "dish", "dishes", "food",
    "near", "from", "at", "on", "my", "is", "are", "can", "you", "have", "within", "below", "than", "less",
}


def stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("es") and tok[-3] in "sxz":
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def tokenize(text: str | None) -> list[str]:
    return [stem(t) for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in _STOP]


@dataclass
class SearchFilters:
    query: str | None = None
    city: str | None = None
    cuisine: str | None = None
    restaurant_id: str | None = None
    dish_id: str | None = None
    budget: int | None = None
    max_eta: int | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    max_spice: int | None = None
    min_spice: int | None = None
    available_only: bool = True
    limit: int = 20
    offset: int = 0


class CatalogueService:
    def __init__(self, session: Session, user_id: str):
        self.s = session
        self.settings = get_settings()
        user = session.get(User, user_id)
        if user is None:
            raise AuthError("Account no longer exists", "USER_NOT_FOUND")
        self.user = user
        profile = session.get(UserProfile, user_id)
        if profile is None:
            raise AuthError("Profile missing", "USER_NOT_FOUND")
        self.profile = profile
        self._centres: dict[str, tuple[float, float]] = {}

    # ---------- constraints & location ----------
    def effective_constraints(self, f: SearchFilters | None = None) -> rules.Constraints:
        """Saved profile tightened (never loosened) by request-level extras."""
        p = self.profile
        f = f or SearchFilters()
        diet = rules.stricter_diet(p.diet, rules.normalize_diet(f.diet) if f.diet else None)
        allergens = sorted(set(p.allergens or []) | set(rules.normalize_user_allergens(f.allergens)))
        city = p.city
        if f.city:
            if p.city and f.city.strip().lower() != p.city.strip().lower():
                raise CommerceError(
                    "CITY_MISMATCH",
                    f"Your delivery city is {p.city}; {f.city} is outside it. Update your profile city to change it.",
                    409,
                )
            city = p.city or f.city.strip()
        budgets = [b for b in (p.budget, f.budget) if b is not None]
        if any(b <= 0 for b in budgets):
            raise CommerceError("INVALID_BUDGET", "budget must be a positive integer (INR)", 422)
        return rules.Constraints(
            diet=diet, allergens=allergens, city=city, budget=min(budgets) if budgets else None,
            max_spice=f.max_spice, min_spice=f.min_spice, max_eta_minutes=f.max_eta,
        )

    def city_centre(self, city: str) -> tuple[float, float] | None:
        key = city.strip().lower()
        if key in self._centres:
            return self._centres[key]
        row = self.s.execute(
            select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(func.lower(Restaurant.city) == key)
        ).one()
        centre = (float(row[0]), float(row[1])) if row[0] is not None else geo.STATIC_CITY_CENTRES.get(key)
        if centre:
            self._centres[key] = centre
        return centre

    def origin(self, restaurant_city: str) -> tuple[float, float, str]:
        p = self.profile
        if p.lat is not None and p.lng is not None:
            return p.lat, p.lng, "profile coordinates"
        centre = self.city_centre(p.city or restaurant_city) or self.city_centre(restaurant_city)
        if centre is None:
            raise CommerceError("NO_LOCATION", "Cannot estimate delivery distance for this city", 422)
        return centre[0], centre[1], f"{p.city or restaurant_city} city-centre estimate (mean restaurant location)"

    def distance_km(self, r: Restaurant) -> tuple[float, str]:
        lat, lng, basis = self.origin(r.city)
        return geo.haversine_km(lat, lng, r.lat, r.lng), basis

    def eta_for(self, r: Restaurant, max_prep: int) -> tuple[int, str, float]:
        km, basis = self.distance_km(r)
        kmph = self.settings.default_delivery_speed_kmph
        travel = geo.travel_minutes(km, kmph)
        eta = int(max_prep) + travel
        text = f"max prep {max_prep} min + travel {travel} min ({km:.1f} km at {kmph:g} km/h from {basis})"
        return eta, text, km

    # ---------- serialisation ----------
    def public_restaurant(self, r: Restaurant) -> dict[str, Any]:
        desc, flagged = safe_display_text(r.description)
        km, basis = self.distance_km(r)
        return {
            "id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
            "description": desc, "description_withheld": flagged,
            "lat": r.lat, "lng": r.lng, "rating": r.rating, "open_hours": r.open_hours,
            "is_open": r.is_open, "price_band": r.price_band,
            "distance_km": round(km, 2),
            "travel_minutes": geo.travel_minutes(km, self.settings.default_delivery_speed_kmph),
            "distance_basis": basis,
        }

    def public_dish(self, d: Dish, r: Restaurant | None = None) -> dict[str, Any]:
        r = r or d.restaurant
        km, _ = self.distance_km(r)
        travel = geo.travel_minutes(km, self.settings.default_delivery_speed_kmph)
        try:
            allergens: list[str] | None = sorted(rules.dish_allergen_set(d.allergens, d.allergen_data_ok))
        except rules.UnreliableAllergenData:
            allergens = None
        return {
            "id": d.id, "name": d.name, "restaurant_id": r.id, "restaurant_name": r.name, "city": r.city,
            "cuisine": r.cuisine, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level, "allergens": allergens, "allergen_data_ok": allergens is not None,
            "price": d.price, "prep_minutes": d.prep_minutes, "rating": d.rating,
            "is_available": d.is_available, "restaurant_open": r.is_open,
            "estimated_delivery_minutes": d.prep_minutes + travel,
        }

    # ---------- reads ----------
    def get_restaurant(self, rid: str) -> Restaurant:
        r = self.s.get(Restaurant, rid.strip().upper()) if rid else None
        if r is None:
            raise NotFound("Restaurant")
        return r

    def list_restaurants(self, *, city: str | None, cuisine: str | None, q: str | None, is_open: bool | None,
                         rid: str | None, limit: int, offset: int) -> dict[str, Any]:
        stmt = select(Restaurant)
        if rid:
            stmt = stmt.where(Restaurant.id == rid.strip().upper())
        if city:
            stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
        if cuisine:
            stmt = stmt.where(func.lower(Restaurant.cuisine).contains(cuisine.strip().lower()))
        if is_open is not None:
            stmt = stmt.where(Restaurant.is_open == is_open)
        rows = list(self.s.scalars(stmt.order_by(Restaurant.id)))
        toks = tokenize(q)
        if toks:
            rows = [r for r in rows if all(t in " ".join(tokenize(r.name + " " + r.cuisine)) for t in toks)]
        total = len(rows)
        page = rows[offset: offset + limit]
        return {"total": total, "limit": limit, "offset": offset, "items": [self.public_restaurant(r) for r in page]}

    def menu(self, restaurant_id: str, f: SearchFilters | None = None) -> dict[str, Any]:
        r = self.get_restaurant(restaurant_id)
        f = f or SearchFilters()
        c = self.effective_constraints(f)
        dishes = list(self.s.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id)))
        shown, hidden = [], {}
        fee = self.settings.delivery_fee_inr
        for d in dishes:
            v = rules.evaluate_dish(d, r, c, check_budget_single=True, fee=fee)
            if v.ok:
                shown.append(self.public_dish(d, r))
            else:
                hidden[v.code or "EXCLUDED"] = hidden.get(v.code or "EXCLUDED", 0) + 1
        return {
            "restaurant": self.public_restaurant(r),
            "dishes": shown,
            "hidden_count": len(dishes) - len(shown),
            "hidden_reasons": hidden,
            "applied_constraints": self.describe(c),
        }

    def describe(self, c: rules.Constraints) -> dict[str, Any]:
        return {
            "diet": c.diet, "allergens": c.allergens, "city": c.city, "budget_inr_including_fee": c.budget,
            "max_spice": c.max_spice, "max_eta_minutes": c.max_eta_minutes,
        }

    def dish_candidates(self, f: SearchFilters, *, rank: bool = True, semantic: dict[str, float] | None = None
                        ) -> tuple[list[tuple[Dish, Restaurant, float]], str, rules.Constraints]:
        """Eligible dishes (strict SQL + guardrail filters) ranked by keyword (+ optional vector) score."""
        c = self.effective_constraints(f)
        fee = self.settings.delivery_fee_inr
        stmt = select(Dish, Restaurant).join(Restaurant, Restaurant.id == Dish.restaurant_id)
        if f.dish_id:
            stmt = stmt.where(Dish.id == f.dish_id.strip().upper())
        if f.restaurant_id:
            stmt = stmt.where(Restaurant.id == f.restaurant_id.strip().upper())
        if c.city:
            stmt = stmt.where(func.lower(Restaurant.city) == c.city.strip().lower())
        if f.cuisine:
            stmt = stmt.where(func.lower(Restaurant.cuisine).contains(f.cuisine.strip().lower()))
        if f.available_only:
            stmt = stmt.where(Restaurant.is_open.is_(True), Dish.is_available.is_(True))
        allowed_types = {"veg": ["veg"], "jain": ["veg"], "eggetarian": ["veg", "egg"], "nonveg": ["veg", "egg", "nonveg"]}[c.diet]
        stmt = stmt.where(Dish.veg_type.in_(allowed_types))
        if c.budget is not None:
            stmt = stmt.where(Dish.price + fee <= c.budget)
        rows = self.s.execute(stmt.order_by(Dish.id)).all()
        toks = tokenize(f.query)
        out: list[tuple[Dish, Restaurant, float]] = []
        mode = "all_terms" if toks else "filters_only"
        partial: list[tuple[Dish, Restaurant, float]] = []
        for d, r in rows:
            if not rules.evaluate_dish(d, r, c, check_budget_single=True, fee=fee).ok:
                continue
            if f.max_eta is not None:
                if self.eta_for(r, d.prep_minutes)[0] > f.max_eta:
                    continue
            score = 0.0
            if toks:
                name_t = set(tokenize(d.name))
                other_t = set(tokenize(f"{r.cuisine} {r.name}"))
                hit_name = sum(1 for t in toks if t in name_t)
                hit_any = sum(1 for t in toks if t in name_t or t in other_t)
                score = (3 * hit_name + hit_any) / (4 * len(toks))
                if hit_any == len(toks):
                    out.append((d, r, score + (semantic or {}).get(d.id, 0.0) * 0.25))
                elif hit_any > 0:
                    partial.append((d, r, score + (semantic or {}).get(d.id, 0.0) * 0.25))
            else:
                out.append((d, r, (semantic or {}).get(d.id, 0.0)))
        if toks and not out and partial:
            out, mode = partial, "partial_terms"
        elif toks and not out and semantic:
            mode = "semantic_only"
            by_id = {d.id: (d, r) for d, r in ((d, r) for d, r in rows)}
            out = [(by_id[i][0], by_id[i][1], s) for i, s in semantic.items()
                   if i in by_id and rules.evaluate_dish(by_id[i][0], by_id[i][1], c, check_budget_single=True, fee=fee).ok]
        if rank:
            out.sort(key=lambda t: (-t[2], -(t[0].rating or 0), t[0].price, t[0].id))
        return out, mode, c

    def search_dishes(self, f: SearchFilters, semantic: dict[str, float] | None = None) -> dict[str, Any]:
        cands, mode, c = self.dish_candidates(f, semantic=semantic)
        total = len(cands)
        page = cands[f.offset: f.offset + f.limit]
        return {
            "total": total, "limit": f.limit, "offset": f.offset, "match_mode": mode,
            "applied_constraints": self.describe(c),
            "items": [self.public_dish(d, r) for d, r, _ in page],
        }

    def search_restaurants(self, f: SearchFilters, semantic: dict[str, float] | None = None,
                           dishes_per_restaurant: int = 3) -> dict[str, Any]:
        f2 = SearchFilters(**{**f.__dict__, "limit": 10_000, "offset": 0})
        cands, mode, c = self.dish_candidates(f2, semantic=semantic)
        # restaurant-name-only matches also count when the query matches a restaurant
        groups: dict[str, dict[str, Any]] = {}
        for d, r, score in cands:
            g = groups.setdefault(r.id, {"r": r, "dishes": [], "score": 0.0})
            g["dishes"].append((d, score))
            g["score"] = max(g["score"], score)
        ranked = sorted(groups.values(), key=lambda g: (-g["score"], -(g["r"].rating or 0), g["r"].id))
        items = []
        for g in ranked[f.offset: f.offset + f.limit]:
            r: Restaurant = g["r"]
            pub = self.public_restaurant(r)
            pub["eligible_dish_count"] = len(g["dishes"])
            pub["matching_dishes"] = [self.public_dish(d, r) for d, _ in g["dishes"][:dishes_per_restaurant]]
            items.append(pub)
        return {
            "total": len(ranked), "limit": f.limit, "offset": f.offset, "match_mode": mode,
            "applied_constraints": self.describe(c), "items": items,
        }

    def model_safe_dish(self, d: dict[str, Any]) -> dict[str, Any]:
        """Structured, sanitised fields only - what may enter an LLM context."""
        return {
            "id": d["id"], "name": sanitize_structured_label(d["name"]), "restaurant_id": d["restaurant_id"],
            "restaurant": sanitize_structured_label(d["restaurant_name"]), "price": d["price"],
            "veg_type": d["veg_type"], "spice_level": d["spice_level"], "eta": d["estimated_delivery_minutes"],
        }
