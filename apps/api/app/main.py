"""Twiggy Genie FastAPI application mounting REST routes and Streamable HTTP /mcp."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.agent.graph import close_checkpointer, init_checkpointer
from app.api import auth, cart, chat, orders, restaurants
from app.api import eval as eval_router
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.mcp.server import build_mcp_asgi_app, mcp_server
from app.services.simulator import order_simulator

settings = get_settings()
mcp_asgi_app = build_mcp_asgi_app()


class _MCPTrailingSlashMiddleware:
    """Serve /mcp directly without Starlette's 307 redirect to /mcp/.

    Some MCP clients and automated test runners do not follow 307 redirects on POST.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            scope["raw_path"] = b"/mcp/"
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Initialize LangGraph checkpointer and MCP session manager cleanly
    await init_checkpointer()
    async with mcp_server.session_manager.run():
        try:
            yield
        finally:
            await order_simulator.shutdown()
            await close_checkpointer()
            await dispose_engine()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="MCP-enabled food delivery platform and LangGraph ordering agent.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(_MCPTrailingSlashMiddleware)


@app.get("/api/health", tags=["health"])
async def health_check() -> dict[str, object]:
    from sqlalchemy import text

    from app.core.db import get_session_factory

    db_status = "ok"
    restaurants = None
    try:
        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
            try:
                restaurants = (await session.execute(text("SELECT count(*) FROM restaurants"))).scalar_one()
            except Exception:
                restaurants = None
    except Exception as exc:
        db_status = f"error: {type(exc).__name__}"

    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "service": "twiggy-genie-api",
        "db": db_status,
        "restaurants": restaurants,
    }


# REST routers
app.include_router(auth.router)
app.include_router(eval_router.router)
app.include_router(restaurants.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(chat.router)

# Official MCP Streamable HTTP server mounted at /mcp (Bearer-authenticated)
app.mount("/mcp", mcp_asgi_app)
