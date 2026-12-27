"""Order placement, tracking, cancellation, and live SSE streaming endpoints."""

import asyncio
import json
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.api.errors import to_http_exception
from app.core.db import get_db
from app.core.security import get_current_user
from app.models.entities import User
from app.schemas.dto import CancelOrderOutput, OrderDTO, PlaceOrderInput, PlaceOrderOutput
from app.services import commerce
from app.services.guardrails import GuardrailError
from app.services.simulator import TERMINAL_STATUSES, order_simulator

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("", response_model=list[OrderDTO])
async def get_orders(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OrderDTO]:
    return await commerce.list_orders(db, user)


@router.get("/preferences")
async def get_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await commerce.get_user_preferences(db, user)


@router.post("", response_model=PlaceOrderOutput, status_code=status.HTTP_201_CREATED)
async def create_order(
    payload: PlaceOrderInput,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlaceOrderOutput:
    try:
        return await commerce.place_order(
            db,
            user,
            confirmation_id=payload.confirmation_id,
            confirm_high_value=payload.confirm_high_value,
        )
    except GuardrailError as err:
        raise to_http_exception(err) from err


@router.get("/{order_id}", response_model=OrderDTO)
async def get_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderDTO:
    try:
        return await commerce.track_order(db, user, order_id=order_id)
    except GuardrailError as err:
        raise to_http_exception(err) from err


@router.post("/{order_id}/cancel", response_model=CancelOrderOutput)
async def cancel_user_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CancelOrderOutput:
    try:
        return await commerce.cancel_order(db, user, order_id=order_id)
    except GuardrailError as err:
        raise to_http_exception(err) from err


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EventSourceResponse:
    from app.core.db import get_session_factory

    try:
        order = await commerce.track_order(db, user, order_id=order_id)
    except GuardrailError as err:
        raise to_http_exception(err) from err

    async def event_generator() -> AsyncGenerator[dict[str, str], None]:
        queue = order_simulator.subscribe(order_id)
        last_status = order.status
        try:
            initial = {
                "order_id": order.id,
                "status": order.status,
                "eta_mins": order.eta_mins,
                "total_inr": order.total_inr,
                "updated_at": order.updated_at.isoformat(),
            }
            yield {"event": "status", "data": json.dumps(initial)}
            if last_status in TERMINAL_STATUSES:
                return

            # Poll every 3s for elapsed-time status changes AND listen to pub/sub pushes.
            # This guarantees live status transitions on both local servers and Vercel serverless.
            session_factory = get_session_factory()
            for _ in range(18):  # ~54s max per SSE connection; client auto-reconnects seamlessly
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=3.0)
                    new_status = event.get("status")
                    if new_status and new_status != last_status:
                        last_status = new_status
                        yield {"event": "status", "data": json.dumps(event)}
                        if last_status in TERMINAL_STATUSES:
                            return
                except TimeoutError:
                    async with session_factory() as poll_db:
                        latest = await commerce.track_order(poll_db, user, order_id=order_id)
                    if latest.status != last_status:
                        last_status = latest.status
                        payload = {
                            "order_id": latest.id,
                            "status": latest.status,
                            "eta_mins": latest.eta_mins,
                            "total_inr": latest.total_inr,
                            "updated_at": latest.updated_at.isoformat(),
                        }
                        yield {"event": "status", "data": json.dumps(payload)}
                        if last_status in TERMINAL_STATUSES:
                            return
                    else:
                        yield {"event": "ping", "data": "{}"}
        finally:
            order_simulator.unsubscribe(order_id, queue)

    return EventSourceResponse(event_generator())
