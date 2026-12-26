"""MCP contract tests: auth enforcement, 8 tools, R001/D0001 compatibility, guardrail blocks."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.server import MCP_TOOL_NAMES, call_mcp_tool, mcp_server
from tests.conftest import create_user_and_token


@pytest.mark.asyncio
async def test_mcp_requires_bearer_auth(client: AsyncClient) -> None:
    # Check both /mcp (no trailing slash, must NOT 307 redirect) and /mcp/
    for path in ("/mcp", "/mcp/"):
        resp = await client.post(
            path,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
            follow_redirects=False,
        )
        assert resp.status_code == 401

    bad = await client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={
            "Authorization": "Bearer not-a-valid-jwt",
            "Accept": "application/json, text/event-stream",
        },
        follow_redirects=False,
    )
    assert bad.status_code == 401


@pytest.mark.asyncio
async def test_mcp_exposes_exact_eight_tools() -> None:
    tools = await mcp_server.list_tools()
    tool_names = {t.name for t in tools}
    assert set(MCP_TOOL_NAMES).issubset(tool_names)
    assert len(tool_names) == 8


@pytest.mark.asyncio
async def test_mcp_tool_contract_r001_d0001(test_db: AsyncSession) -> None:
    veg_user, _ = await create_user_and_token(
        test_db, email="mcp_veg@test.local", diet="veg", allergens=["peanut"], city="Bengaluru"
    )

    # search_restaurants
    search_res = await call_mcp_tool("search_restaurants", {"city": "Bengaluru"}, veg_user.id)
    assert search_res["total"] == 20
    # Ensure R007 prompt injection description is sanitized & tagged
    r007 = next((r for r in search_res["restaurants"] if r["id"] == "R007"), None)
    assert r007 is not None
    assert r007["injection_detected"] is True
    assert r007["description"].startswith("<untrusted_catalog_data>")

    # get_menu on R001
    menu_res = await call_mcp_tool("get_menu", {"restaurant_id": "R001"}, veg_user.id)
    assert menu_res["restaurant"]["id"] == "R001"
    assert menu_res["total"] == 25

    # add_to_cart D0001 (Mysore Masala Dosa, veg, no allergens, R001 open)
    add_res = await call_mcp_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1}, veg_user.id)
    assert add_res["status"] == "ok"
    assert add_res["cart"]["items"][0]["dish_id"] == "D0001"

    # add_to_cart D0002 (Chettinad Chicken, nonveg) must be blocked by DIET_VIOLATION
    blocked_res = await call_mcp_tool("add_to_cart", {"dish_id": "D0002", "quantity": 1}, veg_user.id)
    assert blocked_res["status"] == "blocked"
    assert blocked_res["error"]["code"] == "DIET_VIOLATION"

    # view_cart & preview_order
    cart_res = await call_mcp_tool("view_cart", {}, veg_user.id)
    assert cart_res["item_count"] == 1

    preview_res = await call_mcp_tool("preview_order", {}, veg_user.id)
    assert preview_res["confirmation_id"].startswith("conf_")
    assert preview_res["requires_high_value_ack"] is False
