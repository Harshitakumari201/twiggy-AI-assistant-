"""Confirmation token security tests: expired, wrong-user, reused, tampered cart."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import OrderConfirmation
from app.services import commerce
from app.services.guardrails import GuardrailError
from tests.conftest import create_user_and_token, find_dish


@pytest.mark.asyncio
async def test_expired_confirmation_rejected(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="exp@test.local", diet="nonveg")
    dish = await find_dish(test_db, is_open=True, no_allergens=True)

    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)
    preview = await commerce.preview_order(test_db, user)

    # Backdate expiry
    await test_db.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.id == preview.confirmation_id)
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=10))
    )
    await test_db.commit()

    with pytest.raises(GuardrailError) as exc_info:
        await commerce.place_order(
            test_db, user, confirmation_id=preview.confirmation_id, start_simulator=False
        )
    assert exc_info.value.code == "CONFIRMATION_EXPIRED"


@pytest.mark.asyncio
async def test_wrong_user_confirmation_rejected(test_db: AsyncSession) -> None:
    alice, _ = await create_user_and_token(test_db, email="alice@test.local", diet="nonveg")
    bob, _ = await create_user_and_token(test_db, email="bob@test.local", diet="nonveg")
    dish = await find_dish(test_db, is_open=True, no_allergens=True)

    await commerce.add_to_cart(test_db, alice, dish_id=dish.id, quantity=1)
    preview = await commerce.preview_order(test_db, alice)

    with pytest.raises(GuardrailError) as exc_info:
        await commerce.place_order(
            test_db, bob, confirmation_id=preview.confirmation_id, start_simulator=False
        )
    assert exc_info.value.code == "CONFIRMATION_WRONG_USER"


@pytest.mark.asyncio
async def test_reused_confirmation_rejected(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="reuse@test.local", diet="nonveg")
    dish = await find_dish(test_db, is_open=True, no_allergens=True)

    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)
    preview = await commerce.preview_order(test_db, user)
    await commerce.place_order(
        test_db, user, confirmation_id=preview.confirmation_id, start_simulator=False
    )

    # Re-add item and try reusing same confirmation_id
    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)
    with pytest.raises(GuardrailError) as exc_info:
        await commerce.place_order(
            test_db, user, confirmation_id=preview.confirmation_id, start_simulator=False
        )
    assert exc_info.value.code == "CONFIRMATION_REUSED"


@pytest.mark.asyncio
async def test_tampered_cart_hash_mismatch_rejected(test_db: AsyncSession) -> None:
    user, _ = await create_user_and_token(test_db, email="tamper@test.local", diet="nonveg")
    dish = await find_dish(test_db, is_open=True, no_allergens=True)

    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)
    preview = await commerce.preview_order(test_db, user)

    # Tamper with cart after preview_order
    await commerce.add_to_cart(test_db, user, dish_id=dish.id, quantity=1)

    with pytest.raises(GuardrailError) as exc_info:
        await commerce.place_order(
            test_db, user, confirmation_id=preview.confirmation_id, start_simulator=False
        )
    assert exc_info.value.code == "CONFIRMATION_CART_MISMATCH"
