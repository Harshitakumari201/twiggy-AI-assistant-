"""LangChain tool wrappers delegating directly to the 8 Twiggy Genie MCP tools."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.mcp.server import call_mcp_tool
from app.schemas.dto import DietType


class _SearchRestaurantsArgs(BaseModel):
    query: str | None = Field(default=None, description="Keyword matching restaurant name, cuisine, or dish.")
    cuisine: str | None = Field(default=None, description="Exact cuisine filter (e.g., South Indian, Biryani, Chinese).")
    max_price: int | None = Field(default=None, description="Maximum minimum dish price in INR.")
    min_rating: float | None = Field(default=None, description="Minimum restaurant rating (0-5).")
    max_eta_mins: int | None = Field(default=None, description="Maximum ETA in minutes.")
    city: str | None = Field(default=None, description="City name; defaults to user's profile city.")


class _GetMenuArgs(BaseModel):
    restaurant_id: str = Field(description="Restaurant ID such as R001.")
    diet_filter: DietType | None = Field(default=None, description="Optional diet filter: veg, jain, eggetarian, nonveg.")
    max_price: int | None = Field(default=None, description="Maximum dish price in INR.")
    spice_level: int | None = Field(default=None, ge=0, le=5, description="Maximum spice level (0-5).")


class _AddToCartArgs(BaseModel):
    dish_id: str = Field(description="Exact dish ID such as D0001.")
    quantity: int = Field(default=1, ge=1, le=50, description="Quantity to add.")


class _EmptyArgs(BaseModel):
    pass


class _PlaceOrderArgs(BaseModel):
    confirmation_id: str = Field(description="Confirmation token returned by preview_order (conf_...).")
    confirm_high_value: bool = Field(
        default=False,
        description="Set true ONLY after explicit user acknowledgment when total > 2000 INR.",
    )


class _OrderIdArgs(BaseModel):
    order_id: str = Field(description="Order ID such as ord_...")


def build_mcp_langchain_tools(user_id: str) -> list[StructuredTool]:
    """Create LangChain StructuredTools bound to the user's isolated MCP context."""

    async def _invoke(name: str, **kwargs: Any) -> str:
        payload = {k: v for k, v in kwargs.items() if v is not None}
        result = await call_mcp_tool(name, payload, user_id)
        return json.dumps(result, ensure_ascii=False)

    async def search_restaurants(
        query: str | None = None,
        cuisine: str | None = None,
        max_price: int | None = None,
        min_rating: float | None = None,
        max_eta_mins: int | None = None,
        city: str | None = None,
    ) -> str:
        return await _invoke(
            "search_restaurants",
            query=query,
            cuisine=cuisine,
            max_price=max_price,
            min_rating=min_rating,
            max_eta_mins=max_eta_mins,
            city=city,
        )

    async def get_menu(
        restaurant_id: str,
        diet_filter: DietType | None = None,
        max_price: int | None = None,
        spice_level: int | None = None,
    ) -> str:
        return await _invoke(
            "get_menu",
            restaurant_id=restaurant_id,
            diet_filter=diet_filter,
            max_price=max_price,
            spice_level=spice_level,
        )

    async def add_to_cart(dish_id: str, quantity: int = 1) -> str:
        return await _invoke("add_to_cart", dish_id=dish_id, quantity=quantity)

    async def view_cart() -> str:
        return await _invoke("view_cart")

    async def preview_order() -> str:
        return await _invoke("preview_order")

    async def place_order(confirmation_id: str, confirm_high_value: bool = False) -> str:
        return await _invoke(
            "place_order",
            confirmation_id=confirmation_id,
            confirm_high_value=confirm_high_value,
        )

    async def track_order(order_id: str) -> str:
        return await _invoke("track_order", order_id=order_id)

    async def cancel_order(order_id: str) -> str:
        return await _invoke("cancel_order", order_id=order_id)

    return [
        StructuredTool.from_function(
            coroutine=search_restaurants,
            name="search_restaurants",
            description="Search restaurants with ETA = max dish prep time + Haversine travel time.",
            args_schema=_SearchRestaurantsArgs,
        ),
        StructuredTool.from_function(
            coroutine=get_menu,
            name="get_menu",
            description="Get a restaurant's menu with optional diet, max price, and spice level filters.",
            args_schema=_GetMenuArgs,
        ),
        StructuredTool.from_function(
            coroutine=add_to_cart,
            name="add_to_cart",
            description="Add a dish to cart. Runs strict open-restaurant, diet, allergen, and single-restaurant guardrails.",
            args_schema=_AddToCartArgs,
        ),
        StructuredTool.from_function(
            coroutine=view_cart,
            name="view_cart",
            description="View current cart items, total INR, ETA, and warnings.",
            args_schema=_EmptyArgs,
        ),
        StructuredTool.from_function(
            coroutine=preview_order,
            name="preview_order",
            description="Create a 5-minute single-use confirmation_id for the current cart.",
            args_schema=_EmptyArgs,
        ),
        StructuredTool.from_function(
            coroutine=place_order,
            name="place_order",
            description="Place an order atomically with a valid confirmation_id. Orders > 2000 require confirm_high_value=True.",
            args_schema=_PlaceOrderArgs,
        ),
        StructuredTool.from_function(
            coroutine=track_order,
            name="track_order",
            description="Track status and ETA of an order.",
            args_schema=_OrderIdArgs,
        ),
        StructuredTool.from_function(
            coroutine=cancel_order,
            name="cancel_order",
            description="Cancel an order (allowed only in PLACED or ACCEPTED states).",
            args_schema=_OrderIdArgs,
        ),
    ]
