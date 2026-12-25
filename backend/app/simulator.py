from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.commerce import ORDER_LIFECYCLE, _serialize_order
from app.config import settings
from app.db import SessionLocal
from app.models import Order, OrderEvent, utcnow

logger = logging.getLogger(__name__)

STATUS_NOTES = {
    "ACCEPTED": "Restaurant accepted your order and confirmed ingredient availability.",
    "PREPARING": "Chef is preparing your dishes fresh.",
    "OUT_FOR_DELIVERY": "Delivery partner picked up your order and is on the way.",
    "DELIVERED": "Order delivered! Enjoy your meal.",
}


class OrderEventBroker:
    """In-memory pub/sub broker feeding SSE order status streams."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, order_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        self._subscribers[order_id].add(q)
        return q

    def unsubscribe(self, order_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(order_id)
        if subs:
            subs.discard(q)
            if not subs:
                self._subscribers.pop(order_id, None)

    async def publish(self, order_id: str, payload: dict[str, Any]) -> None:
        subs = list(self._subscribers.get(order_id, ()))
        for q in subs:
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


broker = OrderEventBroker()


class OrderSimulator:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def _schedule_start(self, order_id: str, delay: float) -> None:
        existing = self._tasks.get(order_id)
        if existing and not existing.done():
            return
        task = asyncio.create_task(self._run(order_id, delay), name=f"sim-{order_id}")
        self._tasks[order_id] = task

    def _schedule_stop(self, order_id: str) -> None:
        task = self._tasks.pop(order_id, None)
        if task and not task.done():
            task.cancel()

    def start_for_order(self, order_id: str, step_seconds: float | None = None) -> None:
        delay = step_seconds if step_seconds is not None else settings.order_sim_step_seconds
        try:
            running = asyncio.get_running_loop()
            if self._loop is None or running is self._loop:
                self._schedule_start(order_id, delay)
                return
        except RuntimeError:
            pass
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._schedule_start, order_id, delay)
        else:
            logger.warning("No running event loop bound; simulator skipped for %s", order_id)

    async def _run(self, order_id: str, step_seconds: float) -> None:
        try:
            for next_status in ORDER_LIFECYCLE[1:]:
                await asyncio.sleep(max(0.05, step_seconds))
                payload = self._advance_order(order_id, next_status)
                if payload is None:
                    return
                await broker.publish(order_id, payload)
                if next_status == "DELIVERED":
                    return
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.exception("Simulator error for %s: %s", order_id, exc)
        finally:
            self._tasks.pop(order_id, None)

    def _advance_order(self, order_id: str, next_status: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            order = db.scalar(
                select(Order)
                .where(Order.id == order_id)
                .options(
                    selectinload(Order.items),
                    selectinload(Order.events),
                    selectinload(Order.restaurant),
                )
            )
            if order is None or order.status in {"CANCELLED", "DELIVERED"}:
                return None
            # Don't regress or double-advance
            try:
                cur_idx = ORDER_LIFECYCLE.index(order.status)
                next_idx = ORDER_LIFECYCLE.index(next_status)
                if next_idx <= cur_idx:
                    return None
            except ValueError:
                return None

            now = utcnow()
            order.status = next_status
            order.updated_at = now
            note = STATUS_NOTES.get(next_status, f"Status updated to {next_status}.")
            db.add(OrderEvent(order_id=order.id, status=next_status, note=note, created_at=now))
            db.commit()

            hydrated = db.scalar(
                select(Order)
                .where(Order.id == order.id)
                .options(
                    selectinload(Order.items),
                    selectinload(Order.events),
                    selectinload(Order.restaurant),
                )
            )
            if hydrated is None:
                return None
            return _serialize_order(hydrated).model_dump()

    def stop_for_order(self, order_id: str) -> None:
        try:
            running = asyncio.get_running_loop()
            if self._loop is None or running is self._loop:
                self._schedule_stop(order_id)
                return
        except RuntimeError:
            pass
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._schedule_stop, order_id)
        else:
            self._schedule_stop(order_id)

    def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        self._tasks.clear()


simulator = OrderSimulator()


def format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"
