"""Core commerce service layer shared by REST routes, MCP tools, and LangGraph."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.entities import Cart, CartItem, Dish, Order, OrderConfirmation, Restaurant, User
from app.schemas.dto import (
    AddToCartOutput,
    CancelOrderOutput,
    CartDTO,
    CartItemDTO,
    DishDTO,
    GetMenuOutput,
    OrderDTO,
    OrderItemSnapshot,
    PlaceOrderOutput,
    PreviewOrderOutput,
    RestaurantDTO,
    SearchRestaurantsOutput,
)
from app.services.guardrails import (
    GuardrailError,
    check_high_value,
    enforce_allergens,
    enforce_diet,
    enforce_high_value_ack,
    enforce_restaurant_open,
    find_allergen_conflicts,
    is_dish_allowed_for_diet,
    sanitize_untrusted_text,
)
from app.services.simulator import compute_simulated_status, order_simulator


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_eta_mins(
    max_prep_minutes: int,
    user_lat: float,
    user_lng: float,
    rest_lat: float,
    rest_lng: float,
) -> tuple[float, int]:
    dist_km = haversine_km(user_lat, user_lng, rest_lat, rest_lng)
    speed = max(get_settings().delivery_speed_kmh, 1.0)
    travel_mins = max(5, math.ceil((dist_km / speed) * 60))
    return round(dist_km, 2), int(max_prep_minutes) + travel_mins


def compute_cart_snapshot_hash(
    restaurant_id: str,
    items: list[CartItemDTO],
    total_inr: int,
) -> str:
    payload = {
        "restaurant_id": restaurant_id,
        "items": sorted(
            [
                {
                    "dish_id": item.dish_id,
                    "unit_price": item.unit_price,
                    "quantity": item.quantity,
                    "line_total": item.line_total,
                }
                for item in items
            ],
            key=lambda x: x["dish_id"],
        ),
        "total_inr": total_inr,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _user_coords(user: User) -> tuple[float, float]:
    addr = user.address or {}
    return float(addr.get("lat", 12.96801)), float(addr.get("lng", 77.58710))


def _serialize_restaurant(
    restaurant: Restaurant,
    user: User,
    *,
    max_prep: int = 20,
    min_price: int | None = None,
    avg_price: int | None = None,
) -> RestaurantDTO:
    u_lat, u_lng = _user_coords(user)
    dist_km, eta_mins = estimate_eta_mins(max_prep, u_lat, u_lng, restaurant.lat, restaurant.lng)
    safe_desc, injection_detected = sanitize_untrusted_text(restaurant.description)
    return RestaurantDTO(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=safe_desc,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=dist_km,
        eta_mins=eta_mins,
        min_dish_price=min_price,
        avg_dish_price=avg_price,
        injection_detected=injection_detected,
    )


def _serialize_dish(dish: Dish, user: User) -> DishDTO:
    diet_ok = is_dish_allowed_for_diet(user.diet, dish.veg_type, dish.jain_friendly)
    conflicts = find_allergen_conflicts(user.allergens, dish.allergens)
    return DishDTO(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens or [],
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        diet_compatible=diet_ok,
        allergen_conflicts=conflicts,
    )


def _serialize_order(order: Order, restaurant_name: str | None = None) -> OrderDTO:
    r_name = restaurant_name or (order.restaurant.name if order.restaurant else order.restaurant_id)
    snapshots = [OrderItemSnapshot(**item) for item in (order.items_snapshot or [])]
    return OrderDTO(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=r_name,
        status=order.status,
        total_inr=order.total_inr,
        items_snapshot=snapshots,
        eta_mins=order.eta_mins,
        created_at=_ensure_utc(order.created_at),
        updated_at=_ensure_utc(order.updated_at),
    )


async def _get_or_create_cart(db: AsyncSession, user_id: str, *, for_update: bool = False) -> Cart:
    stmt = (
        select(Cart)
        .where(Cart.user_id == user_id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish), selectinload(Cart.restaurant))
        .execution_options(populate_existing=True)
    )
    if for_update and db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    result = await db.execute(stmt)
    cart = result.scalar_one_or_none()
    if cart is None:
        cart = Cart(user_id=user_id, restaurant_id=None)
        db.add(cart)
        await db.flush()
        result = await db.execute(
            select(Cart)
            .where(Cart.id == cart.id)
            .options(selectinload(Cart.items).selectinload(CartItem.dish), selectinload(Cart.restaurant))
            .execution_options(populate_existing=True)
        )
        cart = result.scalar_one()
    return cart


def _build_cart_dto(cart: Cart, user: User) -> CartDTO:
    items: list[CartItemDTO] = []
    max_prep = 0
    total_inr = 0
    item_count = 0

    for ci in cart.items:
        dish = ci.dish
        line_total = dish.price * ci.quantity
        total_inr += line_total
        item_count += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        items.append(
            CartItemDTO(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish.allergens or [],
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
                prep_minutes=dish.prep_minutes,
            )
        )

    eta_mins: int | None = None
    if cart.restaurant is not None and items:
        u_lat, u_lng = _user_coords(user)
        _, eta_mins = estimate_eta_mins(max_prep, u_lat, u_lng, cart.restaurant.lat, cart.restaurant.lng)

    warnings: list[str] = []
    requires_hv = check_high_value(total_inr)
    if requires_hv:
        threshold = get_settings().high_value_threshold_inr
        warnings.append(
            f"High-value order: total ₹{total_inr} exceeds ₹{threshold}. Explicit confirmation is required."
        )
    if total_inr > user.default_budget and user.default_budget > 0:
        warnings.append(f"Cart total ₹{total_inr} is above your default budget of ₹{user.default_budget}.")
    if cart.restaurant is not None and not cart.restaurant.is_open:
        warnings.append(f"{cart.restaurant.name} is currently closed.")

    return CartDTO(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant.name if cart.restaurant else None,
        restaurant_is_open=cart.restaurant.is_open if cart.restaurant else None,
        items=items,
        item_count=item_count,
        total_inr=total_inr,
        eta_mins=eta_mins,
        requires_high_value_ack=requires_hv,
        warnings=warnings,
    )


async def search_restaurants(
    db: AsyncSession,
    user: User,
    *,
    query: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_mins: int | None = None,
    city: str | None = None,
) -> SearchRestaurantsOutput:
    target_city = (city or user.city).strip()
    stmt = select(Restaurant)
    if target_city and target_city.lower() != "all":
        stmt = stmt.where(func.lower(Restaurant.city) == target_city.lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)

    restaurants = (await db.execute(stmt.order_by(Restaurant.rating.desc()))).scalars().all()
    if not restaurants:
        return SearchRestaurantsOutput(restaurants=[], total=0, user_city=user.city)

    rest_ids = [r.id for r in restaurants]
    stats_stmt = (
        select(
            Dish.restaurant_id,
            func.max(Dish.prep_minutes).label("max_prep"),
            func.min(Dish.price).label("min_price"),
            func.avg(Dish.price).label("avg_price"),
        )
        .where(Dish.restaurant_id.in_(rest_ids))
        .group_by(Dish.restaurant_id)
    )
    stats_rows = (await db.execute(stats_stmt)).all()
    stats_map = {
        row.restaurant_id: (int(row.max_prep or 20), int(row.min_price or 0), round(float(row.avg_price or 0)))
        for row in stats_rows
    }

    # Load dishes once for matching restaurants so we can attach top 3 relevant safe dishes per restaurant
    all_dishes_stmt = select(Dish).where(Dish.restaurant_id.in_(rest_ids)).order_by(Dish.rating.desc(), Dish.price.asc())
    all_rest_dishes = (await db.execute(all_dishes_stmt)).scalars().all()
    dishes_by_rest: dict[str, list[Dish]] = {}
    for d in all_rest_dishes:
        dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

    # Optional query matching against restaurant name, cuisine, description, or dish names
    q_lower = query.strip().lower() if query and query.strip() else None

    results: list[RestaurantDTO] = []
    for rest in restaurants:
        rest_dishes = dishes_by_rest.get(rest.id, [])
        matching_query_dishes = (
            [d for d in rest_dishes if q_lower in d.name.lower()] if q_lower else rest_dishes
        )
        if q_lower:
            haystack = f"{rest.name} {rest.cuisine} {rest.description}".lower()
            if q_lower not in haystack and not matching_query_dishes:
                continue

        # Prefer safe dishes matching the user's diet, allergens, query, and max_price
        safe_pool = [
            d
            for d in rest_dishes
            if is_dish_allowed_for_diet(user.diet, d.veg_type, d.jain_friendly)
            and not find_allergen_conflicts(user.allergens, d.allergens)
            and (max_price is None or d.price <= max_price)
        ]
        if q_lower:
            q_safe = [d for d in safe_pool if q_lower in d.name.lower()]
            other_safe = [d for d in safe_pool if q_lower not in d.name.lower()]
            top_candidates = (q_safe + other_safe)[:3]
        else:
            top_candidates = safe_pool[:3]

        max_prep, min_price, avg_price = stats_map.get(rest.id, (20, 0, 0))
        dto = _serialize_restaurant(rest, user, max_prep=max_prep, min_price=min_price, avg_price=avg_price)
        dto.top_dishes = [_serialize_dish(d, user) for d in top_candidates]

        if max_price is not None and min_price > max_price:
            continue
        if max_eta_mins is not None and dto.eta_mins is not None and dto.eta_mins > max_eta_mins:
            continue
        results.append(dto)

    # Sort open restaurants first, prioritizing ones with safe query-matching dishes and higher rating
    if q_lower:
        results.sort(
            key=lambda r: (
                r.is_open,
                any(q_lower in d.name.lower() for d in r.top_dishes),
                r.rating,
            ),
            reverse=True,
        )
    else:
        results.sort(key=lambda r: (r.is_open, r.rating), reverse=True)

    return SearchRestaurantsOutput(restaurants=results, total=len(results), user_city=user.city)


async def get_menu(
    db: AsyncSession,
    user: User,
    *,
    restaurant_id: str,
    diet_filter: str | None = None,
    max_price: int | None = None,
    spice_level: int | None = None,
) -> GetMenuOutput:
    rest_result = await db.execute(select(Restaurant).where(Restaurant.id == restaurant_id))
    restaurant = rest_result.scalar_one_or_none()
    if restaurant is None:
        raise GuardrailError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' was not found.",
            http_status=404,
            details={"restaurant_id": restaurant_id},
        )

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id)
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= spice_level)

    all_dishes = (await db.execute(stmt.order_by(Dish.rating.desc(), Dish.price.asc()))).scalars().all()
    if diet_filter:
        all_dishes = [
            d for d in all_dishes if is_dish_allowed_for_diet(diet_filter, d.veg_type, d.jain_friendly)
        ]

    max_prep = max((d.prep_minutes for d in all_dishes), default=20)
    min_price = min((d.price for d in all_dishes), default=None)
    avg_price = round(sum(d.price for d in all_dishes) / len(all_dishes)) if all_dishes else None

    rest_dto = _serialize_restaurant(
        restaurant,
        user,
        max_prep=max_prep,
        min_price=min_price,
        avg_price=avg_price,
    )
    dish_dtos = [_serialize_dish(d, user) for d in all_dishes]
    return GetMenuOutput(restaurant=rest_dto, dishes=dish_dtos, total=len(dish_dtos))


async def add_to_cart(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
) -> AddToCartOutput:
    if quantity < 1:
        raise GuardrailError(
            code="INVALID_QUANTITY",
            message="Quantity must be at least 1.",
            http_status=400,
        )

    dish_stmt = select(Dish).where(Dish.id == dish_id).options(selectinload(Dish.restaurant))
    dish = (await db.execute(dish_stmt)).scalar_one_or_none()
    if dish is None:
        raise GuardrailError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' was not found.",
            http_status=404,
            details={"dish_id": dish_id},
        )

    restaurant = dish.restaurant
    # 1. Restaurant open check
    enforce_restaurant_open(restaurant.id, restaurant.name, restaurant.is_open)
    # 2. Diet hierarchy check
    enforce_diet(user.diet, dish.name, dish.id, dish.veg_type, dish.jain_friendly)
    # 3. Allergen intersection check
    enforce_allergens(user.allergens, dish.name, dish.id, dish.allergens)

    cart = await _get_or_create_cart(db, user.id, for_update=True)

    # 4. Single-restaurant rule (hard reject with RESTAURANT_MISMATCH)
    if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id and cart.items:
        current_name = cart.restaurant.name if cart.restaurant else cart.restaurant_id
        raise GuardrailError(
            code="RESTAURANT_MISMATCH",
            message=(
                f"Your cart already has items from '{current_name}' ({cart.restaurant_id}). "
                f"Clear your cart before adding dishes from '{restaurant.name}' ({restaurant.id})."
            ),
            http_status=409,
            details={
                "current_restaurant_id": cart.restaurant_id,
                "current_restaurant_name": current_name,
                "requested_restaurant_id": restaurant.id,
                "requested_restaurant_name": restaurant.name,
            },
        )

    cart.restaurant_id = restaurant.id
    existing_item = next((ci for ci in cart.items if ci.dish_id == dish.id), None)
    if existing_item is not None:
        existing_item.quantity += quantity
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    cart.updated_at = datetime.now(UTC)
    await db.commit()

    refreshed = await _get_or_create_cart(db, user.id)
    cart_dto = _build_cart_dto(refreshed, user)
    return AddToCartOutput(
        cart=cart_dto,
        message=f"Added {quantity} × {dish.name} from {restaurant.name} to cart.",
    )


async def update_cart_item(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int,
) -> CartDTO:
    cart = await _get_or_create_cart(db, user.id, for_update=True)
    target = next((ci for ci in cart.items if ci.dish_id == dish_id), None)
    if target is None:
        raise GuardrailError(
            code="CART_ITEM_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in your cart.",
            http_status=404,
            details={"dish_id": dish_id},
        )

    if quantity <= 0:
        await db.delete(target)
    else:
        target.quantity = quantity
    await db.flush()

    remaining = (
        await db.execute(select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart.id))
    ).scalar_one()
    if remaining == 0:
        cart.restaurant_id = None
    cart.updated_at = datetime.now(UTC)
    await db.commit()
    refreshed = await _get_or_create_cart(db, user.id)
    return _build_cart_dto(refreshed, user)


async def clear_cart(db: AsyncSession, user: User) -> CartDTO:
    cart = await _get_or_create_cart(db, user.id, for_update=True)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.updated_at = datetime.now(UTC)
    await db.commit()
    refreshed = await _get_or_create_cart(db, user.id)
    return _build_cart_dto(refreshed, user)


async def view_cart(db: AsyncSession, user: User) -> CartDTO:
    cart = await _get_or_create_cart(db, user.id)
    return _build_cart_dto(cart, user)


async def preview_order(db: AsyncSession, user: User) -> PreviewOrderOutput:
    cart = await _get_or_create_cart(db, user.id)
    cart_dto = _build_cart_dto(cart, user)
    if not cart_dto.items or not cart.restaurant_id or not cart.restaurant:
        raise GuardrailError(
            code="EMPTY_CART",
            message="Your cart is empty. Add at least one dish before previewing an order.",
            http_status=400,
        )

    enforce_restaurant_open(cart.restaurant.id, cart.restaurant.name, cart.restaurant.is_open)

    snapshot_hash = compute_cart_snapshot_hash(cart.restaurant_id, cart_dto.items, cart_dto.total_inr)
    ttl = get_settings().confirmation_ttl_seconds
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl)

    confirmation = OrderConfirmation(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        cart_snapshot_hash=snapshot_hash,
        total_inr=cart_dto.total_inr,
        requires_high_value_ack=cart_dto.requires_high_value_ack,
        expires_at=expires_at,
        used_at=None,
    )
    db.add(confirmation)
    await db.commit()
    await db.refresh(confirmation)

    return PreviewOrderOutput(
        confirmation_id=confirmation.id,
        expires_at=_ensure_utc(confirmation.expires_at),
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant.name,
        items=cart_dto.items,
        total_inr=cart_dto.total_inr,
        eta_mins=cart_dto.eta_mins or 25,
        requires_high_value_ack=confirmation.requires_high_value_ack,
        cart_snapshot_hash=snapshot_hash,
        warnings=cart_dto.warnings,
    )


async def place_order(
    db: AsyncSession,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
    start_simulator: bool = True,
) -> PlaceOrderOutput:
    now = datetime.now(UTC)

    # Lock confirmation row inside transaction (SELECT ... FOR UPDATE on Postgres)
    conf_stmt = select(OrderConfirmation).where(OrderConfirmation.id == confirmation_id)
    if db.bind and db.bind.dialect.name == "postgresql":
        conf_stmt = conf_stmt.with_for_update()
    confirmation = (await db.execute(conf_stmt)).scalar_one_or_none()

    if confirmation is None:
        raise GuardrailError(
            code="INVALID_CONFIRMATION",
            message=f"Confirmation '{confirmation_id}' was not found.",
            http_status=404,
            details={"confirmation_id": confirmation_id},
        )
    if confirmation.user_id != user.id:
        raise GuardrailError(
            code="CONFIRMATION_WRONG_USER",
            message="Confirmation token does not belong to the authenticated user.",
            http_status=403,
            details={"confirmation_id": confirmation_id},
        )
    if confirmation.used_at is not None:
        raise GuardrailError(
            code="CONFIRMATION_REUSED",
            message="This confirmation token has already been used.",
            http_status=409,
            details={"confirmation_id": confirmation_id},
        )
    if _ensure_utc(confirmation.expires_at) <= now:
        raise GuardrailError(
            code="CONFIRMATION_EXPIRED",
            message="This confirmation token has expired. Call preview_order again.",
            http_status=409,
            details={"confirmation_id": confirmation_id},
        )

    cart = await _get_or_create_cart(db, user.id, for_update=True)
    cart_dto = _build_cart_dto(cart, user)
    if not cart_dto.items or not cart.restaurant_id or not cart.restaurant:
        raise GuardrailError(
            code="EMPTY_CART",
            message="Your cart is empty.",
            http_status=400,
        )

    # Re-validate restaurant open status
    enforce_restaurant_open(cart.restaurant.id, cart.restaurant.name, cart.restaurant.is_open)

    # Recompute cart snapshot hash and ensure cart wasn't tampered with
    current_hash = compute_cart_snapshot_hash(cart.restaurant_id, cart_dto.items, cart_dto.total_inr)
    if current_hash != confirmation.cart_snapshot_hash or cart_dto.total_inr != confirmation.total_inr:
        raise GuardrailError(
            code="CONFIRMATION_CART_MISMATCH",
            message="Your cart changed after preview_order. Call preview_order again to confirm the updated cart.",
            http_status=409,
            details={
                "confirmation_id": confirmation_id,
                "expected_total_inr": confirmation.total_inr,
                "current_total_inr": cart_dto.total_inr,
            },
        )

    # High-value order confirmation (> ₹2,000)
    enforce_high_value_ack(cart_dto.total_inr, confirm_high_value)

    # Re-run diet and allergen guardrails defensively before committing order
    for item in cart_dto.items:
        enforce_diet(user.diet, item.dish_name, item.dish_id, item.veg_type, item.jain_friendly)
        enforce_allergens(user.allergens, item.dish_name, item.dish_id, item.allergens)

    items_snapshot: list[dict[str, Any]] = [
        {
            "dish_id": item.dish_id,
            "dish_name": item.dish_name,
            "veg_type": item.veg_type,
            "jain_friendly": item.jain_friendly,
            "allergens": item.allergens,
            "unit_price": item.unit_price,
            "quantity": item.quantity,
            "line_total": item.line_total,
        }
        for item in cart_dto.items
    ]

    order = Order(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        confirmation_id=confirmation.id,
        status="PLACED",
        total_inr=cart_dto.total_inr,
        items_snapshot=items_snapshot,
        eta_mins=cart_dto.eta_mins or 25,
        created_at=now,
        updated_at=now,
    )
    confirmation.used_at = now
    db.add(order)

    # Clear cart atomically
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    restaurant_name = cart.restaurant.name
    cart.restaurant_id = None
    cart.updated_at = now

    await db.commit()
    await db.refresh(order)

    order_dto = _serialize_order(order, restaurant_name=restaurant_name)
    order_simulator.publish(
        order.id,
        {
            "order_id": order.id,
            "status": order.status,
            "eta_mins": order.eta_mins,
            "total_inr": order.total_inr,
            "updated_at": _ensure_utc(order.updated_at).isoformat(),
        },
    )
    if start_simulator:
        order_simulator.start(order.id)

    return PlaceOrderOutput(
        order=order_dto,
        message=f"Order {order.id} placed at {restaurant_name} for ₹{order.total_inr}. ETA: {order.eta_mins} mins.",
    )


async def _sync_order_status(db: AsyncSession, order: Order) -> bool:
    """Advance an active order based on elapsed time (serverless-safe). Returns True if changed."""
    expected = compute_simulated_status(order.status, order.created_at)
    if expected != order.status:
        order.status = expected
        order.updated_at = datetime.now(UTC)
        return True
    return False


async def list_orders(db: AsyncSession, user: User) -> list[OrderDTO]:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .options(selectinload(Order.restaurant))
        .order_by(Order.created_at.desc())
    )
    orders = (await db.execute(stmt)).scalars().all()
    changed = False
    for order in orders:
        if await _sync_order_status(db, order):
            changed = True
    if changed:
        await db.commit()
    return [_serialize_order(o) for o in orders]


async def get_user_preferences(db: AsyncSession, user: User) -> dict[str, Any]:
    """Derive lightweight preference memory (G2) from the user's past orders."""
    stmt = (
        select(Order)
        .where(Order.user_id == user.id, Order.status != "CANCELLED")
        .options(selectinload(Order.restaurant))
        .order_by(Order.created_at.desc())
        .limit(20)
    )
    orders = (await db.execute(stmt)).scalars().all()
    if not orders:
        return {"order_count": 0, "favorite_restaurant": None, "top_dishes": [], "summary": ""}

    rest_counts: dict[str, tuple[int, str]] = {}
    dish_counts: dict[str, dict[str, Any]] = {}

    for order in orders:
        r_name = order.restaurant.name if order.restaurant else order.restaurant_id
        prev_c, _ = rest_counts.get(order.restaurant_id, (0, r_name))
        rest_counts[order.restaurant_id] = (prev_c + 1, r_name)
        for item in order.items_snapshot or []:
            did = str(item.get("dish_id", ""))
            if not did:
                continue
            entry = dish_counts.get(did)
            qty = int(item.get("quantity", 1))
            if entry is None:
                dish_counts[did] = {
                    "dish_id": did,
                    "dish_name": item.get("dish_name", did),
                    "restaurant_id": order.restaurant_id,
                    "restaurant_name": r_name,
                    "count": qty,
                }
            else:
                entry["count"] += qty

    fav_rid, (fav_count, fav_name) = max(rest_counts.items(), key=lambda kv: kv[1][0])
    top_dishes = sorted(dish_counts.values(), key=lambda d: d["count"], reverse=True)[:3]
    dish_names = ", ".join(f"{d['dish_name']} (×{d['count']})" for d in top_dishes)
    summary = (
        f"Past orders: {len(orders)}. Favorite restaurant: {fav_name} ({fav_rid}, {fav_count} order(s)). "
        f"Most ordered dishes: {dish_names}."
    )
    return {
        "order_count": len(orders),
        "favorite_restaurant": {"id": fav_rid, "name": fav_name, "orders": fav_count},
        "top_dishes": top_dishes,
        "summary": summary,
    }


async def track_order(db: AsyncSession, user: User, *, order_id: str) -> OrderDTO:
    stmt = select(Order).where(Order.id == order_id).options(selectinload(Order.restaurant))
    order = (await db.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise GuardrailError(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' was not found.",
            http_status=404,
            details={"order_id": order_id},
        )
    if order.user_id != user.id:
        raise GuardrailError(
            code="FORBIDDEN",
            message="You do not have access to this order.",
            http_status=403,
            details={"order_id": order_id},
        )
    if await _sync_order_status(db, order):
        await db.commit()
        await db.refresh(order)
    return _serialize_order(order)


async def cancel_order(db: AsyncSession, user: User, *, order_id: str) -> CancelOrderOutput:
    stmt = select(Order).where(Order.id == order_id).options(selectinload(Order.restaurant))
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    order = (await db.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise GuardrailError(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' was not found.",
            http_status=404,
            details={"order_id": order_id},
        )
    if order.user_id != user.id:
        raise GuardrailError(
            code="FORBIDDEN",
            message="You do not have access to this order.",
            http_status=403,
            details={"order_id": order_id},
        )
    if await _sync_order_status(db, order):
        await db.commit()
        await db.refresh(order)
    if order.status not in {"PLACED", "ACCEPTED"}:
        raise GuardrailError(
            code="CANNOT_CANCEL",
            message=f"Order '{order_id}' cannot be cancelled in status '{order.status}'. Only PLACED or ACCEPTED orders may be cancelled.",
            http_status=409,
            details={"order_id": order_id, "status": order.status},
        )

    order.status = "CANCELLED"
    order.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(order)

    order_simulator.cancel(order.id)
    order_simulator.publish(
        order.id,
        {
            "order_id": order.id,
            "status": order.status,
            "eta_mins": order.eta_mins,
            "total_inr": order.total_inr,
            "updated_at": _ensure_utc(order.updated_at).isoformat(),
        },
    )

    order_dto = _serialize_order(order)
    return CancelOrderOutput(
        order=order_dto,
        message=f"Order {order.id} has been cancelled.",
    )
