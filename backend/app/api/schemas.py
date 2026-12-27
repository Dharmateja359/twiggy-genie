"""Pydantic v2 request models. ``extra='forbid'`` everywhere: unknown fields such
as ``user_id``, ``price`` or ``total`` are rejected, never silently ignored."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProfileFields(Strict):
    diet: str | None = Field(default=None, max_length=24, description="veg | jain | eggetarian | nonveg")
    allergens: list[str] | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=64)
    budget: StrictInt | None = Field(default=None, description="INR, positive integer, includes delivery fee")
    lat: float | None = None
    lng: float | None = None
    delivery_address: str | None = Field(default=None, max_length=300)


class SignupRequest(ProfileFields):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)
    display_name: str | None = Field(default=None, max_length=80)


class LoginRequest(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class ProfileUpdate(ProfileFields):
    display_name: str | None = Field(default=None, max_length=80)

    def present(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class EvalTokenRequest(Strict):
    diet: str = Field(default="nonveg", max_length=24)
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str | None = Field(default=None, max_length=64)
    budget: StrictInt | None = None


class AddCartItem(Strict):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: StrictInt = 1


class PatchCartItem(Strict):
    quantity: StrictInt


class PlaceOrderRequest(Strict):
    confirmation_id: str = Field(min_length=1, max_length=64)
    renewal_id: str | None = Field(default=None, max_length=64)


class ChatRequest(Strict):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = Field(default=None, max_length=36)
