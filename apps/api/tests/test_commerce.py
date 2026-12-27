"""Commerce rules: closed restaurants, single-restaurant cart, >₹2000 ack, cancellation."""

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Order
from app.services import commerce
from app.services.guardrails import GuardrailError
from tests.conftest import create_user_and_token, find_dish


@pytest.mark.asyncio
async def test_closed_restaurant_rejection(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="closed@test.local", diet="nonveg")
    closed_dish = await find_dish(test_db, is_open=False, no_allergens=True)

    with pytest.raises(GuardrailError) as exc_info:
        await commerce.add_to_cart(test_db, user, dish_id=closed_dish.id)

    assert exc_info.value.code == "RESTAURANT_CLOSED"


@pytest.mark.asyncio
async def test_single_restaurant_mismatch_rule(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="mismatch@test.local", diet="nonveg")
    dish_a = await find_dish(test_db, is_open=True, no_allergens=True)
    dish_b = await find_dish(
        test_db, is_open=True, no_allergens=True, exclude_restaurant_id=dish_a.restaurant_id
    )

    await commerce.add_to_cart(test_db, user, dish_id=dish_a.id, quantity=1)

    with pytest.raises(GuardrailError) as exc_info:
        await commerce.add_to_cart(test_db, user, dish_id=dish_b.id, quantity=1)

    assert exc_info.value.code == "RESTAURANT_MISMATCH"

    # Clearing cart allows switching
    await commerce.clear_cart(test_db, user)
    res = await commerce.add_to_cart(test_db, user, dish_id=dish_b.id, quantity=1)
    assert res.cart.restaurant_id == dish_b.restaurant_id


@pytest.mark.asyncio
async def test_high_value_order_requires_explicit_ack(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="hv@test.local", diet="nonveg")
    pricey_dish = await find_dish(test_db, is_open=True, no_allergens=True, min_price=300)

    # 8 * >=300 >= 2400 (> 2000)
    await commerce.add_to_cart(test_db, user, dish_id=pricey_dish.id, quantity=8)
    preview = await commerce.preview_order(test_db, user)
    assert preview.total_inr > 2000
    assert preview.requires_high_value_ack is True

    # Must reject without confirm_high_value=True
    with pytest.raises(GuardrailError) as exc_info:
        await commerce.place_order(
            test_db,
            user,
            confirmation_id=preview.confirmation_id,
            confirm_high_value=False,
            start_simulator=False,
        )
    assert exc_info.value.code == "HIGH_VALUE_ACK_REQUIRED"

    # Must succeed when confirm_high_value=True
    placed = await commerce.place_order(
        test_db,
        user,
        confirmation_id=preview.confirmation_id,
        confirm_high_value=True,
        start_simulator=False,
    )
    assert placed.order.status == "PLACED"
    assert placed.order.total_inr == preview.total_inr


@pytest.mark.asyncio
async def test_cancel_order_state_machine(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="cancel@test.local", diet="nonveg")
    dish = await find_dish(test_db, is_open=True, no_allergens=True)

    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)
    preview = await commerce.preview_order(test_db, user)
    placed = await commerce.place_order(
        test_db,
        user,
        confirmation_id=preview.confirmation_id,
        start_simulator=False,
    )
    # Allowed in PLACED
    cancelled = await commerce.cancel_order(test_db, user, order_id=placed.order.id)
    assert cancelled.order.status == "CANCELLED"

    # Second order moved to PREPARING -> cannot cancel
    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)
    preview2 = await commerce.preview_order(test_db, user)
    placed2 = await commerce.place_order(
        test_db,
        user,
        confirmation_id=preview2.confirmation_id,
        start_simulator=False,
    )
    await test_db.execute(
        update(Order).where(Order.id == placed2.order.id).values(status="PREPARING")
    )
    await test_db.commit()

    with pytest.raises(GuardrailError) as exc_info:
        await commerce.cancel_order(test_db, user, order_id=placed2.order.id)
    assert exc_info.value.code == "CANNOT_CANCEL"


def test_serverless_elapsed_time_status_progression() -> None:
    from datetime import UTC, datetime, timedelta

    from app.services.simulator import compute_simulated_status

    base = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)
    assert compute_simulated_status("PLACED", base, now=base + timedelta(seconds=5), step_seconds=25) == "PLACED"
    assert compute_simulated_status("PLACED", base, now=base + timedelta(seconds=26), step_seconds=25) == "ACCEPTED"
    assert compute_simulated_status("PLACED", base, now=base + timedelta(seconds=55), step_seconds=25) == "PREPARING"
    assert compute_simulated_status("PLACED", base, now=base + timedelta(seconds=80), step_seconds=25) == "OUT_FOR_DELIVERY"
    assert compute_simulated_status("PLACED", base, now=base + timedelta(seconds=120), step_seconds=25) == "DELIVERED"
    # Cancelled orders must never advance
    assert compute_simulated_status("CANCELLED", base, now=base + timedelta(hours=1), step_seconds=25) == "CANCELLED"
