from __future__ import annotations

import secrets
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_user
from app.commerce import add_to_cart_service
from app.db import get_db
from app.guardrails import check_dish_safety
from app.models import Dish, GroupOrder, GroupOrderItem, Restaurant, User
from app.schemas import GroupAddItemRequest, GroupCreateRequest

router = APIRouter(prefix="/api/group-orders", tags=["group-orders"])


def _serialize_group(group: GroupOrder) -> dict:
    subtotal = sum(i.dish.price * i.quantity for i in group.items)
    return {
        "code": group.code,
        "title": group.title,
        "status": group.status,
        "restaurant_id": group.restaurant_id,
        "restaurant_name": group.restaurant.name,
        "restaurant_city": group.restaurant.city,
        "restaurant_is_open": group.restaurant.is_open,
        "subtotal": subtotal,
        "item_count": sum(i.quantity for i in group.items),
        "items": [
            {
                "id": i.id,
                "participant_name": i.participant_name,
                "dish_id": i.dish_id,
                "dish_name": i.dish.name,
                "veg_type": i.dish.veg_type,
                "unit_price": i.dish.price,
                "quantity": i.quantity,
                "line_total": i.dish.price * i.quantity,
            }
            for i in group.items
        ],
    }


@router.post("")
def create_group_order(
    payload: GroupCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rest = db.get(Restaurant, payload.restaurant_id.strip().upper())
    if rest is None:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    if not rest.is_open:
        raise HTTPException(status_code=409, detail=f"'{rest.name}' is currently closed.")
    code = secrets.token_hex(4).upper()
    group = GroupOrder(
        code=code,
        host_user_id=user.id,
        restaurant_id=rest.id,
        title=payload.title.strip(),
        status="OPEN",
    )
    db.add(group)
    db.commit()
    hydrated = db.scalar(
        select(GroupOrder)
        .where(GroupOrder.code == code)
        .options(selectinload(GroupOrder.restaurant), selectinload(GroupOrder.items).selectinload(GroupOrderItem.dish))
    )
    assert hydrated is not None
    return _serialize_group(hydrated)


@router.get("/{code}")
def get_group_order(code: str, db: Session = Depends(get_db)) -> dict:
    group = db.scalar(
        select(GroupOrder)
        .where(GroupOrder.code == code.strip().upper())
        .options(selectinload(GroupOrder.restaurant), selectinload(GroupOrder.items).selectinload(GroupOrderItem.dish))
    )
    if group is None:
        raise HTTPException(status_code=404, detail="Group order link not found.")
    return _serialize_group(group)


@router.post("/{code}/items")
def add_group_item(code: str, payload: GroupAddItemRequest, db: Session = Depends(get_db)) -> dict:
    group = db.scalar(
        select(GroupOrder)
        .where(GroupOrder.code == code.strip().upper())
        .options(selectinload(GroupOrder.restaurant))
    )
    if group is None:
        raise HTTPException(status_code=404, detail="Group order link not found.")
    if group.status != "OPEN":
        raise HTTPException(status_code=409, detail="This group order is already locked or imported.")
    dish = db.get(Dish, payload.dish_id.strip().upper())
    if dish is None or dish.restaurant_id != group.restaurant_id:
        raise HTTPException(status_code=400, detail="Dish does not belong to this group order's restaurant.")
    if not group.restaurant.is_open:
        raise HTTPException(status_code=409, detail="Restaurant is closed.")

    db.add(
        GroupOrderItem(
            group_code=group.code,
            participant_name=payload.participant_name.strip(),
            dish_id=dish.id,
            quantity=payload.quantity,
        )
    )
    db.commit()
    hydrated = db.scalar(
        select(GroupOrder)
        .where(GroupOrder.code == group.code)
        .options(selectinload(GroupOrder.restaurant), selectinload(GroupOrder.items).selectinload(GroupOrderItem.dish))
    )
    assert hydrated is not None
    return _serialize_group(hydrated)


@router.post("/{code}/import-to-cart")
def import_group_to_host_cart(
    code: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Host imports items from the shared group link; unsafe items for host are skipped and reported."""
    group = db.scalar(
        select(GroupOrder)
        .where(GroupOrder.code == code.strip().upper(), GroupOrder.host_user_id == user.id)
        .options(selectinload(GroupOrder.restaurant), selectinload(GroupOrder.items).selectinload(GroupOrderItem.dish))
    )
    if group is None:
        raise HTTPException(status_code=404, detail="Group order not found or you are not the host.")

    added = []
    skipped = []
    for item in group.items:
        safety = check_dish_safety(
            user_diet=user.diet,
            user_allergens=user.allergens or [],
            dish_name=item.dish.name,
            dish_veg_type=item.dish.veg_type,
            jain_friendly=item.dish.jain_friendly,
            dish_allergens=item.dish.allergens or [],
            restaurant_is_open=group.restaurant.is_open,
            restaurant_name=group.restaurant.name,
        )
        if not safety.safe:
            skipped.append({"dish_id": item.dish_id, "dish_name": item.dish.name, "participant": item.participant_name, "reasons": safety.reasons})
            continue
        res = add_to_cart_service(db, user, dish_id=item.dish_id, quantity=item.quantity, clear_existing=(len(added) == 0))
        if res.ok:
            added.append({"dish_id": item.dish_id, "dish_name": item.dish.name, "participant": item.participant_name, "quantity": item.quantity})
        else:
            skipped.append({"dish_id": item.dish_id, "dish_name": item.dish.name, "participant": item.participant_name, "reasons": [res.message]})

    if added:
        group.status = "IMPORTED"
        db.commit()
    return {"ok": True, "added": added, "skipped": skipped}
