from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.commerce import (
    add_to_cart_service,
    clear_cart_service,
    preview_order_service,
    update_cart_item_service,
    view_cart_service,
)
from app.db import get_db
from app.models import User
from app.schemas import CartAddRequest, CartOut, CartUpdateRequest, PreviewOrderOut

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartOut)
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CartOut:
    return view_cart_service(db, user)


@router.post("/items", response_model=CartOut)
def add_cart_item(
    payload: CartAddRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    res = add_to_cart_service(
        db,
        user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        replace_dish_id=payload.replace_dish_id,
        clear_existing=payload.clear_existing,
        max_budget=payload.max_budget,
    )
    if not res.ok:
        code = 404 if res.error_code == "DISH_NOT_FOUND" else 409 if res.error_code in {"DIFFERENT_RESTAURANT", "RESTAURANT_CLOSED"} else 400
        raise HTTPException(status_code=code, detail=res.model_dump())
    return res


@router.patch("/items/{dish_id}", response_model=CartOut)
def update_cart_item(
    dish_id: str,
    payload: CartUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    res = update_cart_item_service(db, user, dish_id=dish_id, quantity=payload.quantity, max_budget=payload.max_budget)
    if not res.ok:
        raise HTTPException(status_code=400, detail=res.model_dump())
    return res


@router.delete("", response_model=CartOut)
def clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CartOut:
    return clear_cart_service(db, user)


@router.post("/preview", response_model=PreviewOrderOut)
def preview_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> PreviewOrderOut:
    res = preview_order_service(db, user)
    if not res.ok:
        raise HTTPException(status_code=400, detail=res.model_dump())
    return res
