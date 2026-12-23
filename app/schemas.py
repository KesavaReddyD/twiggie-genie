"""Pydantic request and response schemas shared by REST and MCP (SPEC-02, SPEC-04)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models import Diet, OrderStatus, VegType


class ProfileOut(BaseModel):
    diet: Diet
    allergens: list[str]
    budget: int
    city: str
    address_line: str
    lat: float
    lng: float


class ProfileUpdate(BaseModel):
    diet: Diet | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, gt=0)
    city: str | None = None
    address_line: str | None = Field(default=None, min_length=1, max_length=250)
    lat: float | None = None
    lng: float | None = None


class MeOut(BaseModel):
    id: uuid.UUID
    email: str | None
    name: str
    profile: ProfileOut


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    city: str
    address_line: str | None = Field(default=None, max_length=250)
    diet: Diet = Diet.VEG
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, gt=0)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    token: str
    user: MeOut


class TokenResponse(BaseModel):
    token: str


class EvalTokenRequest(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, gt=0)


# --- Commerce schemas (SPEC-04) ---


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int
    unsafe_reasons: list[str] = Field(default_factory=list)


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    description_flagged: bool = False
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    distance_km: float
    travel_minutes: int


class RestaurantHit(RestaurantOut):
    matching_dishes: list[DishOut]


class SearchResult(BaseModel):
    restaurants: list[RestaurantHit]
    total_found: int
    hidden_unsafe_count: int
    applied_filters: dict[str, Any]
    note: str | None = None


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    hidden_unsafe_count: int
    hidden_reasons: dict[str, int]


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    line_total: int
    veg_type: VegType
    allergens: list[str]
    spice_level: int


class CartOut(BaseModel):
    restaurant: RestaurantOut | None
    items: list[CartItemOut]
    total: int
    eta_minutes: int | None
    warnings: list[str] = Field(default_factory=list)


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant: RestaurantOut
    items: list[CartItemOut]
    total: int
    eta_minutes: int
    delivery_address: str
    requires_high_value_ack: bool
    warnings: list[str]
    instructions: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=64)
    acknowledge_high_value: bool = False


class TimelineStep(BaseModel):
    status: OrderStatus
    at: datetime
    reached: bool


class OrderOut(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant: RestaurantOut
    items: list[CartItemOut]
    total: int
    eta_minutes: int
    minutes_remaining: int
    delivery_address: str
    placed_at: datetime
    timeline: list[TimelineStep]
    cancellable: bool
