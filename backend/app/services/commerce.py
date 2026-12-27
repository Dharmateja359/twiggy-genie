"""THE commerce layer. REST routes, MCP tools and (through MCP) the agent all
call these methods: one set of transactions and guardrails.

Every method is scoped to ``self.user`` (the verified principal). No method
accepts a user id, a price or a total from a caller.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import CommerceError, NotFound
from app.core.security import hash_token, new_secret_token, tokens_equal
from app.database.models import (
    Cart, CartItem, Dish, Order, OrderConfirmation, OrderItem, OrderStatusEvent, Restaurant, UserProfile, as_utc, utcnow,
)
from app.guardrails import rules
from app.services.catalogue import CatalogueService, SearchFilters

ORDER_FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
TERMINAL = {"DELIVERED", "CANCELLED"}


def iso(dt: datetime | None) -> str | None:
    return as_utc(dt).isoformat().replace("+00:00", "Z") if dt else None


def _verdict_error(v: rules.Verdict) -> CommerceError:
    return CommerceError(v.code or "NOT_ELIGIBLE", v.reason or "Not eligible", 409)


class CommerceService(CatalogueService):
    # ===================== profile =====================
    def profile_dict(self) -> dict[str, Any]:
        p = self.profile
        return {
            "diet": p.diet, "allergens": list(p.allergens or []), "city": p.city, "budget": p.budget,
            "lat": p.lat, "lng": p.lng, "delivery_address": p.delivery_address, "version": p.version,
        }

    def known_cities(self) -> dict[str, str]:
        rows = self.s.scalars(select(Restaurant.city).distinct()).all()
        return {c.lower(): c for c in rows}

    def update_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        p = self.profile
        if "diet" in data and data["diet"] is not None:
            p.diet = rules.normalize_diet(data["diet"])
        if "allergens" in data and data["allergens"] is not None:
            p.allergens = rules.normalize_user_allergens(data["allergens"])
        if "city" in data:
            city = data["city"]
            if city is None or not str(city).strip():
                p.city = None
            else:
                known = self.known_cities()
                canon = known.get(str(city).strip().lower())
                if known and canon is None:
                    raise CommerceError("CITY_UNSUPPORTED", f"We do not deliver in '{city}'. Supported: {', '.join(sorted(known.values()))}", 422)
                p.city = canon or str(city).strip()
        if "budget" in data:
            b = data["budget"]
            if b is not None and (isinstance(b, bool) or not isinstance(b, int) or b <= 0):
                raise CommerceError("INVALID_BUDGET", "budget must be a positive integer (INR)", 422)
            p.budget = b
        if "lat" in data or "lng" in data:
            lat, lng = data.get("lat", p.lat), data.get("lng", p.lng)
            if (lat is None) != (lng is None):
                raise CommerceError("INVALID_LOCATION", "lat and lng must be supplied together", 422)
            if lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise CommerceError("INVALID_LOCATION", "coordinates out of range", 422)
            p.lat, p.lng = lat, lng
        if "delivery_address" in data:
            p.delivery_address = (data["delivery_address"] or None)
        if "display_name" in data and data["display_name"] is not None:
            self.user.display_name = str(data["display_name"])[:80]
        p.version += 1
        p.updated_at = utcnow()
        self._invalidate_confirmations("profile_changed")
        self.s.flush()
        return self.profile_dict()

    # ===================== cart =====================
    def _cart(self, create: bool = True) -> Cart | None:
        cart = self.s.scalar(select(Cart).where(Cart.user_id == self.user.id).with_for_update())
        if cart is None and create:
            cart = Cart(id=secrets.token_hex(16), user_id=self.user.id, version=1)
            self.s.add(cart)
            self.s.flush()
        return cart

    def _invalidate_confirmations(self, reason: str) -> None:
        self.s.execute(
            update(OrderConfirmation)
            .where(OrderConfirmation.user_id == self.user.id, OrderConfirmation.consumed_at.is_(None),
                   OrderConfirmation.invalidated_at.is_(None))
            .values(invalidated_at=utcnow(), invalid_reason=reason)
        )

    def _touch_cart(self, cart: Cart, reason: str = "cart_changed") -> None:
        cart.version += 1
        cart.updated_at = utcnow()
        self._invalidate_confirmations(reason)

    def _item_issue(self, it: CartItem, c: rules.Constraints) -> rules.Verdict:
        d = it.dish
        return rules.evaluate_dish(d, d.restaurant, c)

    def cart_view(self, cart: Cart | None = None) -> dict[str, Any]:
        cart = cart or self._cart()
        assert cart is not None
        c = self.effective_constraints()
        fee = self.settings.delivery_fee_inr if cart.items else 0
        items, subtotal, issues = [], 0, []
        for it in cart.items:
            d = it.dish
            v = self._item_issue(it, c)
            line = d.price * it.quantity
            subtotal += line
            items.append({
                "id": it.id, "dish_id": d.id, "name": d.name, "quantity": it.quantity, "unit_price": d.price,
                "line_total": line, "price_changed": d.price != it.unit_price, "veg_type": d.veg_type,
                "issue": None if v.ok else {"code": v.code, "message": v.reason},
            })
            if not v.ok:
                issues.append({"dish_id": d.id, "code": v.code, "message": v.reason})
        total = subtotal + fee
        if c.budget is not None and total > c.budget and cart.items:
            issues.append({"dish_id": None, "code": "BUDGET_EXCEEDED", "message": f"Total ₹{total} exceeds your ₹{c.budget} budget"})
        rest = None
        eta = None
        if cart.items:
            r = cart.items[0].dish.restaurant
            rest = {"id": r.id, "name": r.name, "city": r.city}
            e, basis, _ = self.eta_for(r, max(i.dish.prep_minutes for i in cart.items))
            eta = {"estimated_delivery_minutes": e, "basis": basis}
        return {
            "cart_id": cart.id, "version": cart.version, "restaurant": rest, "items": items,
            "subtotal": subtotal, "delivery_fee": fee, "total": total, "eta": eta, "issues": issues,
            "can_checkout": bool(items) and not issues, "budget": c.budget,
            "limits": {"max_item_quantity": self.settings.max_item_quantity, "max_cart_units": self.settings.max_cart_units},
        }

    def _check_qty(self, q: Any, *, allow_zero: bool = False) -> int:
        if isinstance(q, bool) or not isinstance(q, int):
            raise CommerceError("INVALID_QUANTITY", "quantity must be an integer", 422)
        lo = 0 if allow_zero else 1
        if q < lo:
            raise CommerceError("INVALID_QUANTITY", "quantity must be at least 1", 422)
        if q > self.settings.max_item_quantity:
            raise CommerceError("QUANTITY_LIMIT", f"At most {self.settings.max_item_quantity} of one item per order", 422)
        return q

    def _require_profile_city(self) -> None:
        if not self.profile.city:
            raise CommerceError("PROFILE_INCOMPLETE", "Set your delivery city in your profile before ordering", 409)

    def add_to_cart(self, dish_id: str, quantity: int = 1, mode: str = "add") -> dict[str, Any]:
        if mode not in ("add", "set", "remove"):
            raise CommerceError("INVALID_MODE", "mode must be add, set or remove", 422)
        dish = self.s.get(Dish, (dish_id or "").strip().upper())
        if dish is None:
            raise NotFound("Dish")
        cart = self._cart()
        assert cart is not None
        existing = next((i for i in cart.items if i.dish_id == dish.id), None)
        if mode == "remove":
            if existing is None:
                raise NotFound("Cart item")
            self._remove(cart, existing)
            return self.cart_view(cart)
        q = self._check_qty(quantity)
        new_q = q + (existing.quantity if existing and mode == "add" else 0)
        self._check_qty(new_q)
        self._apply_line(cart, dish, new_q, existing)
        return self.cart_view(cart)

    def _apply_line(self, cart: Cart, dish: Dish, new_q: int, existing: CartItem | None) -> None:
        self._require_profile_city()
        c = self.effective_constraints()
        r = dish.restaurant
        v = rules.evaluate_dish(dish, r, c)
        if not v.ok:
            raise _verdict_error(v)
        if cart.items and cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
            raise CommerceError("CROSS_RESTAURANT", "Your cart has items from another restaurant. Finish or empty it first.", 409)
        units = sum(i.quantity for i in cart.items if i is not existing) + new_q
        if units > self.settings.max_cart_units:
            raise CommerceError("CART_UNITS_LIMIT", f"A cart can hold at most {self.settings.max_cart_units} items", 422)
        subtotal = sum(i.dish.price * i.quantity for i in cart.items if i is not existing) + dish.price * new_q
        total = subtotal + self.settings.delivery_fee_inr
        if c.budget is not None and total > c.budget:
            raise CommerceError(
                "BUDGET_EXCEEDED",
                f"That would make the total ₹{total} (incl. ₹{self.settings.delivery_fee_inr} delivery), over your ₹{c.budget} budget",
                409, {"total": total, "budget": c.budget},
            )
        if existing is None:
            cart.items.append(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=new_q, unit_price=dish.price, dish=dish))
        else:
            existing.quantity = new_q
            existing.unit_price = dish.price
        cart.restaurant_id = dish.restaurant_id
        self._touch_cart(cart)
        self.s.flush()

    def _remove(self, cart: Cart, item: CartItem) -> None:
        cart.items.remove(item)
        self.s.delete(item)
        if not cart.items:
            cart.restaurant_id = None
        self._touch_cart(cart)
        self.s.flush()

    def _own_item(self, item_id: int) -> tuple[Cart, CartItem]:
        cart = self._cart()
        assert cart is not None
        item = next((i for i in cart.items if i.id == item_id), None)
        if item is None:
            raise NotFound("Cart item")  # same answer for other users' items
        return cart, item

    def update_item(self, item_id: int, quantity: int) -> dict[str, Any]:
        cart, item = self._own_item(item_id)
        q = self._check_qty(quantity)
        self._apply_line(cart, item.dish, q, item)
        return self.cart_view(cart)

    def delete_item(self, item_id: int) -> dict[str, Any]:
        cart, item = self._own_item(item_id)
        self._remove(cart, item)
        return self.cart_view(cart)

    # ===================== pricing / validation =====================
    def _validate_and_quote(self, cart: Cart, *, reprice: bool) -> dict[str, Any]:
        if not cart.items:
            raise CommerceError("CART_EMPTY", "Your cart is empty", 409)
        self._require_profile_city()
        c = self.effective_constraints()
        first_r = cart.items[0].dish.restaurant
        units = 0
        lines = []
        for it in cart.items:
            d = it.dish
            if d.restaurant_id != first_r.id or (cart.restaurant_id and d.restaurant_id != cart.restaurant_id):
                raise CommerceError("CROSS_RESTAURANT", "Cart mixes restaurants", 409)
            v = rules.evaluate_dish(d, d.restaurant, c)
            if not v.ok:
                raise _verdict_error(v)
            self._check_qty(it.quantity)
            units += it.quantity
            if reprice and it.unit_price != d.price:
                it.unit_price = d.price
            lines.append({"dish_id": d.id, "name": d.name, "quantity": it.quantity, "unit_price": d.price,
                          "line_total": d.price * it.quantity})
        if units > self.settings.max_cart_units:
            raise CommerceError("CART_UNITS_LIMIT", f"A cart can hold at most {self.settings.max_cart_units} items", 422)
        subtotal = sum(l["line_total"] for l in lines)
        fee = self.settings.delivery_fee_inr
        total = subtotal + fee
        if c.budget is not None and total > c.budget:
            raise CommerceError("BUDGET_EXCEEDED", f"Total ₹{total} (incl. ₹{fee} delivery) exceeds your ₹{c.budget} budget", 409,
                                {"total": total, "budget": c.budget})
        eta, basis, _ = self.eta_for(first_r, max(i.dish.prep_minutes for i in cart.items))
        return {
            "restaurant": {"id": first_r.id, "name": first_r.name, "city": first_r.city},
            "items": lines, "subtotal": subtotal, "delivery_fee": fee, "total": total,
            "estimated_delivery_minutes": eta, "eta_basis": basis,
        }

    def _quote_hash(self, cart: Cart, quote: dict[str, Any]) -> str:
        payload = {
            "u": self.user.id, "c": cart.id, "cv": cart.version, "pv": self.profile.version,
            "r": quote["restaurant"]["id"], "i": [(l["dish_id"], l["quantity"], l["unit_price"]) for l in quote["items"]],
            "s": quote["subtotal"], "f": quote["delivery_fee"], "t": quote["total"],
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    # ===================== preview / place =====================
    def preview_order(self) -> dict[str, Any]:
        cart = self._cart()
        assert cart is not None
        before = [(i.id, i.unit_price) for i in cart.items]
        quote = self._validate_and_quote(cart, reprice=True)
        if before != [(i.id, i.unit_price) for i in cart.items]:
            self._touch_cart(cart, "repriced")  # price snapshots moved: version must move too
        self._invalidate_confirmations("superseded")
        now = utcnow()
        expires = now + timedelta(minutes=self.settings.confirmation_ttl_minutes)
        cid = new_secret_token("cfm")
        high = quote["total"] > self.settings.high_value_threshold_inr
        self.s.add(OrderConfirmation(
            id=cid, user_id=self.user.id, cart_id=cart.id, cart_version=cart.version,
            profile_version=self.profile.version, quote_hash=self._quote_hash(cart, quote), quote=quote,
            total=quote["total"], requires_renewal=high, created_at=now, expires_at=expires,
        ))
        self.s.flush()
        return {
            "success": True, **quote, "requires_confirmation": True,
            "requires_renewed_approval": high,
            "high_value_threshold": self.settings.high_value_threshold_inr,
            "expires_at": iso(expires), "confirmation_id": cid,
            "cart_version": cart.version,
        }

    def place_order(self, confirmation_id: str, renewal_id: str | None = None) -> dict[str, Any]:
        """Consume a valid confirmation exactly once. The *caller* (client/agent) must
        have collected explicit human assent before calling this."""
        now = utcnow()
        conf = None
        if isinstance(confirmation_id, str) and 8 <= len(confirmation_id) <= 64:
            conf = self.s.execute(
                select(OrderConfirmation)
                .where(OrderConfirmation.id == confirmation_id, OrderConfirmation.user_id == self.user.id)
                .with_for_update().execution_options(populate_existing=True)
            ).scalar_one_or_none()
        if conf is None:
            raise CommerceError("CONFIRMATION_NOT_FOUND", "Unknown confirmation. Request a new order preview.", 404)
        if conf.consumed_at is not None:
            raise CommerceError("CONFIRMATION_USED", "This confirmation was already used.", 409)
        if conf.invalidated_at is not None:
            raise CommerceError("CONFIRMATION_INVALIDATED", "Your cart or profile changed after this preview. Request a new preview.", 409)
        if as_utc(conf.expires_at) <= now:
            raise CommerceError("CONFIRMATION_EXPIRED", "This quote has expired. Request a fresh preview.", 410)
        cart = self._cart(create=False)
        if cart is None or cart.id != conf.cart_id or cart.version != conf.cart_version or self.profile.version != conf.profile_version:
            raise CommerceError("STALE_CART", "Your cart or profile changed after this preview. Request a new preview.", 409)
        # full re-validation + server-side repricing (diet, allergens, availability, budget, totals)
        quote = self._validate_and_quote(cart, reprice=False)
        if self._quote_hash(cart, quote) != conf.quote_hash:
            raise CommerceError("PRICE_CHANGED", "Prices or totals changed since the preview. Request a new preview.", 409)

        if conf.requires_renewal:
            if conf.first_approved_at is None:
                token = new_secret_token("rnw")
                conf.first_approved_at = now
                conf.renewal_hash = hash_token(token)
                self.s.flush()
                return {
                    "success": True, "placed": False, "requires_renewed_approval": True, "renewal_id": token,
                    "total": conf.total, "confirmation_id": conf.id, "expires_at": iso(conf.expires_at),
                    "message": (f"Total ₹{conf.total} is above ₹{self.settings.high_value_threshold_inr}. A second, separate human "
                                "approval is required: ask the user to approve this exact quote again, then call place_order "
                                "with the same confirmation_id and this renewal_id."),
                }
            if not renewal_id or not conf.renewal_hash or not tokens_equal(hash_token(renewal_id), conf.renewal_hash):
                raise CommerceError("RENEWED_APPROVAL_REQUIRED",
                                    "A distinct renewed approval (renewal_id from the first approval) is required for this high-value order.", 428)

        res = self.s.execute(
            update(OrderConfirmation)
            .where(OrderConfirmation.id == conf.id, OrderConfirmation.consumed_at.is_(None),
                   OrderConfirmation.invalidated_at.is_(None), OrderConfirmation.expires_at > now)
            .values(consumed_at=now)
        )
        if res.rowcount != 1:
            raise CommerceError("CONFIRMATION_USED", "This confirmation was already used.", 409)

        order = Order(
            id="ORD-" + secrets.token_hex(5).upper(), user_id=self.user.id, restaurant_id=quote["restaurant"]["id"],
            city=quote["restaurant"]["city"], status="PLACED", subtotal=quote["subtotal"], delivery_fee=quote["delivery_fee"],
            total=quote["total"], eta_minutes=quote["estimated_delivery_minutes"], eta_basis=quote["eta_basis"],
            confirmation_id=conf.id, placed_at=now, status_changed_at=now,
        )
        for l in quote["items"]:
            order.items.append(OrderItem(dish_id=l["dish_id"], name=l["name"], quantity=l["quantity"], unit_price=l["unit_price"]))
        order.events.append(OrderStatusEvent(status="PLACED", at=now, note="Order placed (simulated)"))
        self.s.add(order)
        for it in list(cart.items):
            cart.items.remove(it)
            self.s.delete(it)
        cart.restaurant_id = None
        cart.version += 1
        self.s.execute(update(OrderConfirmation).where(OrderConfirmation.id == conf.id).values(order_id=order.id))
        self._invalidate_confirmations("order_placed")
        self.s.flush()
        return {"success": True, "placed": True, "order": self.order_dict(order), "simulated": True}

    # ===================== orders =====================
    def order_dict(self, o: Order) -> dict[str, Any]:
        return {
            "id": o.id, "status": o.status, "restaurant": {"id": o.restaurant_id, "name": o.restaurant.name, "city": o.city},
            "items": [{"dish_id": i.dish_id, "name": i.name, "quantity": i.quantity, "unit_price": i.unit_price,
                       "line_total": i.unit_price * i.quantity} for i in o.items],
            "subtotal": o.subtotal, "delivery_fee": o.delivery_fee, "total": o.total,
            "estimated_delivery_minutes": o.eta_minutes, "eta_basis": o.eta_basis,
            "estimated_delivery_at": iso(as_utc(o.placed_at) + timedelta(minutes=o.eta_minutes)),
            "placed_at": iso(o.placed_at), "status_changed_at": iso(o.status_changed_at),
            "cancellable": o.status in self.settings.cancel_statuses, "simulated": True,
        }

    def _own_order(self, order_id: str, lock: bool = False) -> Order:
        stmt = select(Order).where(Order.id == (order_id or "").strip().upper(), Order.user_id == self.user.id)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        o = self.s.scalar(stmt)
        if o is None:
            raise NotFound("Order")
        return o

    def get_order(self, order_id: str) -> dict[str, Any]:
        return self.order_dict(self._own_order(order_id))

    def list_orders(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.s.scalars(select(Order).where(Order.user_id == self.user.id).order_by(Order.placed_at.desc()).limit(limit))
        return [self.order_dict(o) for o in rows]

    def track_order(self, order_id: str) -> dict[str, Any]:
        o = self._own_order(order_id)
        d = self.order_dict(o)
        d["timeline"] = [{"status": e.status, "at": iso(e.at), "note": e.note} for e in o.events]
        done = {e.status for e in o.events}
        d["remaining_steps"] = [s for s in ORDER_FLOW if s not in done] if o.status != "CANCELLED" else []
        return d

    def cancel_order(self, order_id: str) -> dict[str, Any]:
        o = self._own_order(order_id, lock=True)
        if o.status == "CANCELLED":
            raise CommerceError("ALREADY_CANCELLED", "This order is already cancelled.", 409)
        if o.status not in self.settings.cancel_statuses:
            raise CommerceError("NOT_CANCELLABLE", f"Order is {o.status}; it can only be cancelled while "
                                f"{' or '.join(sorted(self.settings.cancel_statuses))}.", 409)
        now = utcnow()
        res = self.s.execute(update(Order).where(Order.id == o.id, Order.status == o.status)
                             .values(status="CANCELLED", cancelled_at=now, status_changed_at=now))
        if res.rowcount != 1:
            raise CommerceError("NOT_CANCELLABLE", "Order state changed; it can no longer be cancelled.", 409)
        self.s.add(OrderStatusEvent(order_id=o.id, status="CANCELLED", at=now, note="Cancelled by customer"))
        self.s.flush()
        self.s.refresh(o)
        return self.track_order(o.id)


def advance_due_orders(session: Session, now: datetime | None = None) -> int:
    """Simulator step (restart-safe: all state/timestamps are persisted). Returns #orders advanced."""
    s = get_settings()
    now = now or utcnow()
    dur = {
        "PLACED": s.stage_seconds_placed, "ACCEPTED": s.stage_seconds_accepted,
        "PREPARING": s.stage_seconds_preparing, "OUT_FOR_DELIVERY": s.stage_seconds_out_for_delivery,
    }
    n = 0
    rows = session.scalars(select(Order).where(Order.status.in_(list(dur)))).all()
    for o in rows:
        if (now - as_utc(o.status_changed_at)).total_seconds() < dur[o.status]:
            continue
        nxt = ORDER_FLOW[ORDER_FLOW.index(o.status) + 1]
        values: dict[str, Any] = {"status": nxt, "status_changed_at": now}
        if nxt == "DELIVERED":
            values["delivered_at"] = now
        res = session.execute(update(Order).where(Order.id == o.id, Order.status == o.status).values(**values))
        if res.rowcount == 1:  # conditional update: a concurrent cancel wins, cancelled orders are never revived
            session.add(OrderStatusEvent(order_id=o.id, status=nxt, at=now, note="Simulated progress"))
            n += 1
    return n
