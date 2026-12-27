"""Strict Pydantic v2 schemas shared across REST, MCP, and LangGraph."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]
VegType = Literal["veg", "egg", "nonveg"]
OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


# --- Errors ---


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


# --- User & Auth ---


class AddressDTO(BaseModel):
    lat: float
    lng: float
    line1: str = "City Center"
    name: str | None = None


class UserProfileDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    diet: DietType
    allergens: list[str]
    city: str
    default_budget: int
    address: AddressDTO
    is_eval_user: bool


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=4, max_length=128)
    diet: DietType = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    default_budget: int = Field(default=500, ge=0, le=100000)
    address: AddressDTO | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class UpdateProfileRequest(BaseModel):
    diet: DietType | None = None
    allergens: list[str] | None = None
    city: str | None = None
    default_budget: int | None = Field(default=None, ge=0, le=100000)
    address: AddressDTO | None = None


class AuthResponse(BaseModel):
    token: str
    user: UserProfileDTO


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=0, le=100000)


class EvalTokenResponse(BaseModel):
    token: str
    user: UserProfileDTO


# --- Catalog ---


class DishDTO(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    diet_compatible: bool = True
    allergen_conflicts: list[str] = Field(default_factory=list)


class RestaurantDTO(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str  # Sanitized and wrapped in <untrusted_catalog_data>
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float | None = None
    eta_mins: int | None = None
    min_dish_price: int | None = None
    avg_dish_price: int | None = None
    injection_detected: bool = False
    top_dishes: list[DishDTO] = Field(default_factory=list)


class SearchRestaurantsInput(BaseModel):
    query: str | None = None
    cuisine: str | None = None
    max_price: int | None = Field(default=None, gt=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    max_eta_mins: int | None = Field(default=None, gt=0)
    city: str | None = None


class SearchRestaurantsOutput(BaseModel):
    restaurants: list[RestaurantDTO]
    total: int
    user_city: str


class GetMenuInput(BaseModel):
    restaurant_id: str
    diet_filter: DietType | None = None
    max_price: int | None = Field(default=None, gt=0)
    spice_level: int | None = Field(default=None, ge=0, le=5)


class GetMenuOutput(BaseModel):
    restaurant: RestaurantDTO
    dishes: list[DishDTO]
    total: int


# --- Cart ---


class CartItemDTO(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int
    prep_minutes: int


class CartDTO(BaseModel):
    user_id: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    items: list[CartItemDTO] = Field(default_factory=list)
    item_count: int = 0
    total_inr: int = 0
    eta_mins: int | None = None
    requires_high_value_ack: bool = False
    warnings: list[str] = Field(default_factory=list)


class AddToCartInput(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class AddToCartOutput(BaseModel):
    status: Literal["ok"] = "ok"
    cart: CartDTO
    message: str


# --- Order Confirmation & Orders ---


class PreviewOrderOutput(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemDTO]
    total_inr: int
    eta_mins: int
    requires_high_value_ack: bool
    cart_snapshot_hash: str
    warnings: list[str] = Field(default_factory=list)


class PlaceOrderInput(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class OrderItemSnapshot(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: VegType
    jain_friendly: bool
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int


class OrderDTO(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    status: OrderStatus
    total_inr: int
    items_snapshot: list[OrderItemSnapshot]
    eta_mins: int
    created_at: datetime
    updated_at: datetime


class PlaceOrderOutput(BaseModel):
    status: Literal["ok"] = "ok"
    order: OrderDTO
    message: str


class CancelOrderOutput(BaseModel):
    status: Literal["ok"] = "ok"
    order: OrderDTO
    message: str


# --- Chat ---


class ChatStreamRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = None
