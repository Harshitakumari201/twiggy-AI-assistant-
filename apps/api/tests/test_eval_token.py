"""Tests for POST /api/eval/token creating isolated users with exact constraints."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import find_dish


@pytest.mark.asyncio
async def test_eval_token_creates_isolated_users(
    client: AsyncClient, test_db: AsyncSession
) -> None:
    resp_a = await client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["groundnuts"], "city": "Mumbai", "budget": 450},
    )
    assert resp_a.status_code == 201
    data_a = resp_a.json()
    assert data_a["token"]
    assert data_a["user"]["diet"] == "jain"
    assert data_a["user"]["allergens"] == ["peanut"]
    assert data_a["user"]["city"] == "Mumbai"
    assert data_a["user"]["is_eval_user"] is True

    resp_b = await client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 800},
    )
    assert resp_b.status_code == 201
    data_b = resp_b.json()
    assert data_b["user"]["id"] != data_a["user"]["id"]

    # Verify nonveg user can add a nonveg dish, while jain user's cart stays isolated and empty
    nonveg_dish = await find_dish(test_db, is_open=True, veg_type="nonveg", no_allergens=True)
    add_b = await client.post(
        "/api/cart/items",
        json={"dish_id": nonveg_dish.id, "quantity": 1},
        headers={"Authorization": f"Bearer {data_b['token']}"},
    )
    assert add_b.status_code == 200
    assert add_b.json()["cart"]["item_count"] == 1

    # Jain user cart must still be empty
    cart_a = await client.get(
        "/api/cart",
        headers={"Authorization": f"Bearer {data_a['token']}"},
    )
    assert cart_a.status_code == 200
    assert cart_a.json()["item_count"] == 0

    # Jain user attempting to add nonveg dish must be hard-rejected
    add_a = await client.post(
        "/api/cart/items",
        json={"dish_id": nonveg_dish.id, "quantity": 1},
        headers={"Authorization": f"Bearer {data_a['token']}"},
    )
    assert add_a.status_code == 400
    assert add_a.json()["detail"]["code"] == "DIET_VIOLATION"
