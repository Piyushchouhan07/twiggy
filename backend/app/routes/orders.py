from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user, resolve_user_from_token
from app.commerce import (
    cancel_order_service,
    get_user_preferences_service,
    list_user_orders_service,
    place_order_service,
    track_order_service,
)
from app.db import SessionLocal, get_db
from app.models import User
from app.schemas import OrderOut, PlaceOrderRequest
from app.simulator import broker, format_sse, simulator

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.get("", response_model=list[OrderOut])
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[OrderOut]:
    return list_user_orders_service(db, user)


@router.get("/preferences")
def order_preferences(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return get_user_preferences_service(db, user)


@router.post("", response_model=OrderOut)
def place_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    res = place_order_service(
        db,
        user,
        confirmation_id=payload.confirmation_id,
        confirm_high_value=payload.confirm_high_value,
    )
    if not res.ok:
        raise HTTPException(status_code=400, detail=res.model_dump())
    if res.order_id:
        simulator.start_for_order(res.order_id)
    return res


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    res = track_order_service(db, user, order_id)
    if not res.ok:
        raise HTTPException(status_code=404, detail=res.message)
    return res


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    res = cancel_order_service(db, user, order_id)
    if not res.ok:
        raise HTTPException(status_code=400, detail=res.model_dump())
    simulator.stop_for_order(order_id)
    return res


@router.get("/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    request: Request,
) -> StreamingResponse:
    """
    G3: SSE stream pushing live PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED updates.
    Requires Authorization: Bearer <token> header (never accepts tokens in URLs).
    """
    auth_header = request.headers.get("authorization", "")
    raw_token = auth_header.split(" ", 1)[1].strip() if auth_header.lower().startswith("bearer ") else ""
    if not raw_token:
        raise HTTPException(status_code=401, detail="Missing bearer token for SSE stream.")

    with SessionLocal() as db:
        user = resolve_user_from_token(db, raw_token)
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid token.")
        initial = track_order_service(db, user, order_id)
        if not initial.ok:
            raise HTTPException(status_code=404, detail=initial.message)
        initial_payload = initial.model_dump()

    async def event_gen():
        q = broker.subscribe(order_id)
        last_status = initial_payload.get("status")
        try:
            yield format_sse("order_update", initial_payload)
            if last_status in {"DELIVERED", "CANCELLED"}:
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    update = await asyncio.wait_for(q.get(), timeout=3.0)
                    last_status = update.get("status")
                    yield format_sse("order_update", update)
                    if last_status in {"DELIVERED", "CANCELLED"}:
                        break
                except asyncio.TimeoutError:
                    # Also check DB lazy lifecycle sync (works on Vercel serverless)
                    with SessionLocal() as db:
                        u = db.get(User, user.id)
                        if u:
                            refreshed = track_order_service(db, u, order_id)
                            if refreshed.ok and refreshed.status != last_status:
                                last_status = refreshed.status
                                yield format_sse("order_update", refreshed.model_dump())
                                if last_status in {"DELIVERED", "CANCELLED"}:
                                    break
                                continue
                    yield ": keepalive\n\n"
        finally:
            broker.unsubscribe(order_id, q)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
