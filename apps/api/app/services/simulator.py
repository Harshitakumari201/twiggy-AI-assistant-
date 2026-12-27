"""Lightweight asyncio order-status simulator with SSE pub/sub queues."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.models.entities import Order

logger = logging.getLogger(__name__)

ORDER_PROGRESSION: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})


def compute_simulated_status(
    current_status: str,
    created_at: datetime,
    *,
    now: datetime | None = None,
    step_seconds: float | None = None,
) -> str:
    """Compute order status deterministically from elapsed time since creation.

    Ensures order progression works reliably on both long-running servers and
    stateless serverless platforms (e.g. Vercel) where background tasks don't persist.
    """
    if current_status in TERMINAL_STATUSES:
        return current_status

    delay = max(
        float(step_seconds if step_seconds is not None else get_settings().order_sim_step_seconds),
        1.0,
    )
    created_utc = created_at.replace(tzinfo=UTC) if created_at.tzinfo is None else created_at.astimezone(UTC)
    now_utc = (now or datetime.now(UTC))
    elapsed = max(0.0, (now_utc - created_utc).total_seconds())
    idx = min(int(elapsed // delay), len(ORDER_PROGRESSION) - 1)
    expected = ORDER_PROGRESSION[idx]

    # Never move backward if current_status was already advanced ahead
    try:
        current_idx = ORDER_PROGRESSION.index(current_status)
    except ValueError:
        return expected
    return ORDER_PROGRESSION[max(current_idx, idx)]


class OrderSimulator:
    """Advances placed orders through lifecycle statuses on a background timer."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, order_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers[order_id].add(queue)
        return queue

    def unsubscribe(self, order_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(order_id)
        if subs:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(order_id, None)

    def publish(self, order_id: str, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers.get(order_id, ())):
            queue.put_nowait(event)

    def start(self, order_id: str, *, step_seconds: float | None = None) -> None:
        existing = self._tasks.get(order_id)
        if existing and not existing.done():
            return
        delay = step_seconds if step_seconds is not None else get_settings().order_sim_step_seconds
        task = asyncio.create_task(self._run(order_id, delay), name=f"order-sim-{order_id}")
        self._tasks[order_id] = task

    def cancel(self, order_id: str) -> None:
        task = self._tasks.pop(order_id, None)
        if task and not task.done():
            task.cancel()

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self, order_id: str, step_seconds: float) -> None:
        session_factory = get_session_factory()
        try:
            for next_status in ORDER_PROGRESSION[1:]:
                await asyncio.sleep(step_seconds)
                async with session_factory() as session:
                    result = await session.execute(select(Order).where(Order.id == order_id))
                    order = result.scalar_one_or_none()
                    if order is None or order.status in TERMINAL_STATUSES:
                        return
                    order.status = next_status
                    order.updated_at = datetime.now(UTC)
                    await session.commit()
                    self.publish(
                        order_id,
                        {
                            "order_id": order.id,
                            "status": order.status,
                            "eta_mins": order.eta_mins,
                            "total_inr": order.total_inr,
                            "updated_at": order.updated_at.isoformat(),
                        },
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Order simulator failed for %s", order_id)
        finally:
            self._tasks.pop(order_id, None)


order_simulator = OrderSimulator()
