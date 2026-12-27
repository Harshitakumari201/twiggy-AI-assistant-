"""Official MCP Python SDK Streamable HTTP server mounted at /mcp.

Every request requires `Authorization: Bearer <token>`, validated by ASGI middleware
that isolates the authenticated user via `contextvars.ContextVar`.
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import select
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.db import get_session_factory
from app.core.security import current_user_id, decode_access_token, extract_bearer_token
from app.models.entities import User
from app.schemas.dto import (
    DietType,
)
from app.services import commerce
from app.services.guardrails import GuardrailError

mcp_server = MCPServer(
    "Twiggy Genie",
    instructions=(
        "Food delivery platform MCP server with ironclad dietary, allergen, "
        "closed-restaurant, and two-phase checkout guardrails."
    ),
)


async def _load_authenticated_user(session) -> User:
    uid = current_user_id.get()
    if not uid:
        raise GuardrailError(
            code="UNAUTHORIZED",
            message="Missing authenticated user context for MCP tool call.",
            http_status=401,
        )
    result = await session.execute(select(User).where(User.id == uid))
    user = result.scalar_one_or_none()
    if user is None:
        raise GuardrailError(
            code="UNAUTHORIZED",
            message="Authenticated user not found.",
            http_status=401,
        )
    return user


def _error_payload(err: GuardrailError) -> dict[str, Any]:
    return {
        "status": "blocked",
        "error": err.to_dict(),
    }


@mcp_server.tool()
async def search_restaurants(
    query: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_mins: int | None = None,
    city: str | None = None,
) -> dict[str, Any]:
    """Search restaurants with ETA = max dish prep time + Haversine travel time."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.search_restaurants(
                session,
                user,
                query=query,
                cuisine=cuisine,
                max_price=max_price,
                min_rating=min_rating,
                max_eta_mins=max_eta_mins,
                city=city,
            )
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def get_menu(
    restaurant_id: str,
    diet_filter: DietType | None = None,
    max_price: int | None = None,
    spice_level: int | None = None,
) -> dict[str, Any]:
    """Get a restaurant's menu with optional diet, max price, and max spice level filters."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.get_menu(
                session,
                user,
                restaurant_id=restaurant_id,
                diet_filter=diet_filter,
                max_price=max_price,
                spice_level=spice_level,
            )
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def add_to_cart(dish_id: str, quantity: int = 1) -> dict[str, Any]:
    """Add a dish to the user's cart. Enforces open status, diet hierarchy, allergens, and single-restaurant cart."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.add_to_cart(session, user, dish_id=dish_id, quantity=quantity)
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def view_cart() -> dict[str, Any]:
    """View the authenticated user's current cart, subtotal, ETA, and warnings."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.view_cart(session, user)
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def preview_order() -> dict[str, Any]:
    """Create a 5-minute single-use confirmation_id bound to the user and cart SHA-256 hash."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.preview_order(session, user)
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def place_order(confirmation_id: str, confirm_high_value: bool = False) -> dict[str, Any]:
    """Atomically place an order using a valid confirmation_id. Orders > ₹2,000 require confirm_high_value=True."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.place_order(
                session,
                user,
                confirmation_id=confirmation_id,
                confirm_high_value=confirm_high_value,
            )
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def track_order(order_id: str) -> dict[str, Any]:
    """Get live status and snapshot details for an order belonging to the authenticated user."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.track_order(session, user, order_id=order_id)
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


@mcp_server.tool()
async def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancel an order belonging to the user. Allowed only in PLACED or ACCEPTED states."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            user = await _load_authenticated_user(session)
            result = await commerce.cancel_order(session, user, order_id=order_id)
            return result.model_dump(mode="json")
        except GuardrailError as err:
            return _error_payload(err)


MCP_TOOL_NAMES: tuple[str, ...] = (
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
)


class MCPAuthMiddleware:
    """ASGI middleware authenticating Bearer JWT and isolating ContextVar per /mcp request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        token = extract_bearer_token(headers.get("authorization"))
        if not token:
            response = JSONResponse(
                status_code=401,
                content={"code": "UNAUTHORIZED", "message": "Missing Authorization: Bearer <token> header."},
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        try:
            payload = decode_access_token(token)
        except ValueError as exc:
            response = JSONResponse(
                status_code=401,
                content={"code": "UNAUTHORIZED", "message": str(exc)},
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        user_id = str(payload["sub"])
        uid_reset = current_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user_id.reset(uid_reset)


def build_mcp_asgi_app() -> ASGIApp:
    """Return the authenticated Streamable HTTP ASGI application for mounting at /mcp."""
    # Remote HTTPS deployments (e.g. Vercel) receive requests under public Host headers
    # rather than localhost; authentication is strictly enforced via Bearer JWT middleware.
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
        validate_host=False,
        validate_origin=False,
    )
    raw_app = mcp_server.streamable_http_app(
        streamable_http_path="/",
        json_response=True,
        stateless_http=True,
        transport_security=transport_security,
    )
    return MCPAuthMiddleware(raw_app)


async def call_mcp_tool(tool_name: str, arguments: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Invoke a registered MCPServer tool in-process with isolated user ContextVar.

    Used by LangGraph Genie so it calls the exact same 8 MCP tool definitions,
    schemas, and guardrail enforcement layer as external MCP clients.
    """
    uid_reset = current_user_id.set(user_id)
    try:
        result = await mcp_server.call_tool(tool_name, arguments)
        # mcp 2.x returns CallToolResult with structured_content and/or content blocks
        if hasattr(result, "structured_content") and isinstance(result.structured_content, dict):
            return result.structured_content
        if hasattr(result, "content") and result.content:
            first = result.content[0]
            if hasattr(first, "text"):
                return json.loads(first.text)
            if isinstance(first, dict):
                return first
        if isinstance(result, tuple) and result:
            content = result[0]
            if isinstance(content, list) and content and hasattr(content[0], "text"):
                return json.loads(content[0].text)
        if isinstance(result, dict):
            return result
        return {"result": str(result)}
    except Exception as exc:
        if isinstance(exc, GuardrailError):
            return _error_payload(exc)
        return {"status": "error", "error": {"code": "TOOL_ERROR", "message": str(exc)}}
    finally:
        current_user_id.reset(uid_reset)
