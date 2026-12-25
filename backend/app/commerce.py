from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.geo import estimate_eta, normalize_city
from app.guardrails import (
    calculate_bill,
    check_dish_safety,
    compute_cart_hash,
    get_allergen_status,
    normalize_allergens,
    normalize_diet,
    requires_high_value_reconfirm,
    sanitize_untrusted_text,
)
from app.models import (
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderEvent,
    OrderItem,
    Restaurant,
    User,
    new_uuid,
    utcnow,
)
from app.schemas import (
    CartItemOut,
    CartOut,
    DishOut,
    GetMenuOut,
    OrderEventOut,
    OrderOut,
    PreviewOrderOut,
    RestaurantSummaryOut,
    SearchRestaurantsOut,
)

ORDER_LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}


def _serialize_dish(
    dish: Dish,
    user: User,
    restaurant: Restaurant,
    eta_minutes: int | None = None,
    extra_excluded_allergens: list[str] | None = None,
) -> DishOut:
    safety = check_dish_safety(
        user_diet=user.diet,
        user_allergens=user.allergens or [],
        dish_name=dish.name,
        dish_veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens or [],
        restaurant_is_open=restaurant.is_open,
        restaurant_name=restaurant.name,
        extra_excluded_allergens=extra_excluded_allergens,
    )
    allergen_status, _, allergen_note = get_allergen_status(dish.allergens or [], dish.veg_type)
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens or [],
        allergen_status=allergen_status,  # type: ignore[arg-type]
        allergen_note=allergen_note,
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        eta_minutes=eta_minutes,
        safe_for_user=safety.safe,
        blocked_reasons=safety.reasons or [],
    )


def _serialize_restaurant(
    rest: Restaurant,
    user: User,
    avg_prep: int = 18,
    matching_dishes: list[DishOut] | None = None,
) -> RestaurantSummaryOut:
    dist_km, eta = estimate_eta(avg_prep, user.lat, user.lng, rest.lat, rest.lng)
    sanitized = sanitize_untrusted_text(rest.description)
    return RestaurantSummaryOut(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        distance_km=dist_km,
        eta_minutes=eta,
        merchant_note_untrusted=sanitized["text"],
        injection_suspected=sanitized["injection_suspected"],
        matching_dishes=matching_dishes or [],
    )


def _safe_alternatives_for_user(
    db: Session,
    user: User,
    restaurant: Restaurant | None = None,
    query: str | None = None,
    max_price: int | None = None,
    limit: int = 5,
) -> list[DishOut]:
    stmt = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.is_open.is_(True))
    )
    if restaurant and restaurant.is_open:
        stmt = stmt.where(Dish.restaurant_id == restaurant.id)
    else:
        stmt = stmt.where(func.lower(Restaurant.city) == normalize_city(user.city).lower())
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if query:
        like = f"%{query.strip()}%"
        stmt = stmt.where(or_(Dish.name.ilike(like), Restaurant.cuisine.ilike(like)))
    stmt = stmt.order_by(Dish.rating.desc(), Dish.price.asc()).limit(100)
    results: list[DishOut] = []
    for dish, rest in db.execute(stmt).all():
        _, eta = estimate_eta(dish.prep_minutes, user.lat, user.lng, rest.lat, rest.lng)
        d_out = _serialize_dish(dish, user, rest, eta_minutes=eta)
        if d_out.safe_for_user:
            results.append(d_out)
        if len(results) >= limit:
            break
    return results


def search_restaurants_service(
    db: Session,
    user: User,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    exclude_allergens: list[str] | None = None,
    open_only: bool = False,
    limit: int = 12,
) -> SearchRestaurantsOut:
    target_city = normalize_city(city or user.city)
    stmt = select(Restaurant).options(selectinload(Restaurant.dishes))
    if target_city.lower() != "all":
        stmt = stmt.where(func.lower(Restaurant.city) == target_city.lower())
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    restaurants = list(db.scalars(stmt.order_by(Restaurant.rating.desc())).all())

    has_dish_filter = any(
        [
            veg_only,
            jain_only,
            max_price is not None,
            max_eta_minutes is not None,
            min_spice_level is not None,
            max_spice_level is not None,
            bool(query),
        ]
    )

    q_lower = (query or "").strip().lower()
    # Always enforce user profile diet and allergens in addition to any requested filters
    effective_allergens = sorted(
        set(normalize_allergens(user.allergens)) | set(normalize_allergens(exclude_allergens))
    )
    user_diet = normalize_diet(user.diet)
    if jain_only:
        effective_diet = "jain"
    elif veg_only and user_diet in {"nonveg", "eggetarian"}:
        effective_diet = "veg"
    else:
        effective_diet = user_diet

    summaries: list[RestaurantSummaryOut] = []
    for rest in restaurants:
        rest_name_match = bool(q_lower and (q_lower in rest.name.lower() or q_lower in rest.cuisine.lower()))
        avg_prep = round(sum(d.prep_minutes for d in rest.dishes) / len(rest.dishes)) if rest.dishes else 18
        dist_km, rest_eta = estimate_eta(avg_prep, user.lat, user.lng, rest.lat, rest.lng)

        matching: list[DishOut] = []
        for dish in rest.dishes:
            _, dish_eta = estimate_eta(dish.prep_minutes, user.lat, user.lng, rest.lat, rest.lng)
            if max_price is not None and dish.price > max_price:
                continue
            if max_eta_minutes is not None and dish_eta > max_eta_minutes:
                continue
            if min_spice_level is not None and dish.spice_level < min_spice_level:
                continue
            if max_spice_level is not None and dish.spice_level > max_spice_level:
                continue
            if q_lower and not rest_name_match and q_lower not in dish.name.lower():
                continue

            safety = check_dish_safety(
                user_diet=effective_diet,
                user_allergens=effective_allergens,
                dish_name=dish.name,
                dish_veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                dish_allergens=dish.allergens or [],
                restaurant_is_open=True,  # check dish safety separately so closed restaurants still display cleanly if open_only=False
                restaurant_name=rest.name,
            )
            if not safety.safe:
                continue
            # Also reflect actual open status on the serialized dish
            d_out = _serialize_dish(dish, user, rest, eta_minutes=dish_eta, extra_excluded_allergens=exclude_allergens)
            matching.append(d_out)

        matching.sort(key=lambda d: (-d.rating, d.price, d.eta_minutes or 999))

        if has_dish_filter and not matching and not rest_name_match:
            continue
        if max_eta_minutes is not None and not matching and rest_eta > max_eta_minutes:
            continue
        if has_dish_filter and q_lower and not matching and not rest_name_match:
            continue
        # If dish constraints (like max_price/jain/veg/allergen) were explicitly queried with a dish/cuisine and zero safe dishes remain, skip
        if (cuisine or veg_only or jain_only or max_price is not None or min_spice_level is not None or max_spice_level is not None or exclude_allergens) and not matching:
            continue

        best_eta = min((d.eta_minutes for d in matching if d.eta_minutes is not None), default=rest_eta)
        summary = _serialize_restaurant(rest, user, avg_prep=avg_prep, matching_dishes=matching[:5])
        summary.eta_minutes = best_eta
        summaries.append(summary)

    # Sort open restaurants first, then rating desc, ETA asc
    summaries.sort(key=lambda r: (not r.is_open, -r.rating, r.eta_minutes))
    summaries = summaries[: max(1, min(limit, 50))]

    blocked_note: str | None = None
    if not summaries and effective_allergens:
        blocked_note = (
            f"No matching restaurants in {target_city} had dishes safe for diet='{effective_diet}' "
            f"and allergen-free ({', '.join(effective_allergens)})."
        )
    elif not summaries:
        blocked_note = f"No restaurants in {target_city} matched all requested filters."

    return SearchRestaurantsOut(
        ok=True,
        city=target_city,
        count=len(summaries),
        restaurants=summaries,
        blocked_note=blocked_note,
    )


def get_menu_service(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    query: str | None = None,
    veg_type: str | None = None,
    jain_only: bool = False,
    max_price: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    safe_only: bool = False,
) -> GetMenuOut:
    rest = db.get(Restaurant, restaurant_id.strip().upper())
    if rest is None:
        return GetMenuOut(
            ok=False,
            error_code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' does not exist.",
        )

    stmt = select(Dish).where(Dish.restaurant_id == rest.id)
    if query:
        stmt = stmt.where(Dish.name.ilike(f"%{query.strip()}%"))
    if veg_type:
        stmt = stmt.where(Dish.veg_type == veg_type.strip().lower())
    if jain_only:
        stmt = stmt.where(Dish.jain_friendly.is_(True))
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_spice_level is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice_level)
    if max_spice_level is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice_level)

    dishes = list(db.scalars(stmt.order_by(Dish.rating.desc(), Dish.price.asc())).all())
    avg_prep = round(sum(d.prep_minutes for d in dishes) / len(dishes)) if dishes else 18

    serialized: list[DishOut] = []
    for dish in dishes:
        _, eta = estimate_eta(dish.prep_minutes, user.lat, user.lng, rest.lat, rest.lng)
        d_out = _serialize_dish(dish, user, rest, eta_minutes=eta)
        if safe_only and not d_out.safe_for_user:
            continue
        serialized.append(d_out)

    return GetMenuOut(
        ok=True,
        restaurant=_serialize_restaurant(rest, user, avg_prep=avg_prep),
        dishes=serialized,
        message=None if rest.is_open else f"'{rest.name}' is currently closed and cannot accept orders.",
    )


def view_cart_service(db: Session, user: User) -> CartOut:
    rows = list(
        db.scalars(
            select(CartItem)
            .where(CartItem.user_id == user.id)
            .options(selectinload(CartItem.dish).selectinload(Dish.restaurant))
            .order_by(CartItem.created_at.asc())
        ).all()
    )
    if not rows:
        return CartOut(
            ok=True,
            user_budget=user.default_budget,
            high_value_threshold=settings.high_value_threshold_inr,
        )

    rest = rows[0].dish.restaurant
    max_prep = max(r.dish.prep_minutes for r in rows)
    dist_km, eta = estimate_eta(max_prep, user.lat, user.lng, rest.lat, rest.lng)

    items: list[CartItemOut] = []
    subtotal = 0
    item_count = 0
    for r in rows:
        line_total = r.dish.price * r.quantity
        subtotal += line_total
        item_count += r.quantity
        items.append(
            CartItemOut(
                dish_id=r.dish.id,
                dish_name=r.dish.name,
                veg_type=r.dish.veg_type,
                jain_friendly=r.dish.jain_friendly,
                spice_level=r.dish.spice_level,
                allergens=r.dish.allergens or [],
                unit_price=r.dish.price,
                quantity=r.quantity,
                line_total=line_total,
                prep_minutes=r.dish.prep_minutes,
            )
        )

    delivery_fee, gst, total = calculate_bill(subtotal)
    return CartOut(
        ok=True,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        restaurant_is_open=rest.is_open,
        eta_minutes=eta,
        distance_km=dist_km,
        items=items,
        item_count=item_count,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        gst=gst,
        total=total,
        user_budget=user.default_budget,
        exceeds_budget=total > user.default_budget,
        budget_warning=(
            f"Cart total ₹{total} exceeds your default profile budget of ₹{user.default_budget}."
            if total > user.default_budget
            else None
        ),
        requires_high_value_confirm=requires_high_value_reconfirm(total),
        high_value_threshold=settings.high_value_threshold_inr,
    )


def add_to_cart_service(
    db: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_dish_id: str | None = None,
    clear_existing: bool = False,
    max_budget: int | None = None,
) -> CartOut:
    if quantity < 1 or quantity > 50:
        cart = view_cart_service(db, user)
        cart.ok = False
        cart.error_code = "INVALID_QUANTITY"
        cart.message = "Quantity must be between 1 and 50."
        return cart

    dish = db.scalar(
        select(Dish)
        .where(Dish.id == dish_id.strip().upper())
        .options(selectinload(Dish.restaurant))
    )
    if dish is None:
        cart = view_cart_service(db, user)
        cart.ok = False
        cart.error_code = "DISH_NOT_FOUND"
        cart.message = f"Dish '{dish_id}' does not exist."
        return cart

    rest = dish.restaurant
    # Hard code guardrails: closed restaurant, diet, allergen
    safety = check_dish_safety(
        user_diet=user.diet,
        user_allergens=user.allergens or [],
        dish_name=dish.name,
        dish_veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens or [],
        restaurant_is_open=rest.is_open,
        restaurant_name=rest.name,
    )
    if not safety.safe:
        alternatives = _safe_alternatives_for_user(
            db,
            user,
            restaurant=rest if rest.is_open else None,
            max_price=dish.price + 100,
            limit=5,
        )
        cart = view_cart_service(db, user)
        cart.ok = False
        cart.error_code = safety.error_code
        cart.message = " ".join(safety.reasons or ["Dish blocked by safety guardrails."])
        cart.alternatives = alternatives
        return cart

    existing_items = list(
        db.scalars(
            select(CartItem)
            .where(CartItem.user_id == user.id)
            .options(selectinload(CartItem.dish).selectinload(Dish.restaurant))
        ).all()
    )

    if replace_dish_id:
        rep_id = replace_dish_id.strip().upper()
        for ci in list(existing_items):
            if ci.dish_id == rep_id:
                db.delete(ci)
                existing_items.remove(ci)
        db.flush()

    if existing_items:
        current_rest = existing_items[0].dish.restaurant
        if current_rest.id != rest.id:
            if not clear_existing:
                cart = view_cart_service(db, user)
                cart.ok = False
                cart.error_code = "DIFFERENT_RESTAURANT"
                cart.message = (
                    f"Your cart currently has items from '{current_rest.name}' ({current_rest.id}). "
                    f"Pass clear_existing=true to switch to '{rest.name}' ({rest.id})."
                )
                return cart
            for ci in existing_items:
                db.delete(ci)
            db.flush()

    target_item = db.scalar(
        select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
    )
    if max_budget is not None:
        other_subtotal = sum(
            ci.dish.price * ci.quantity
            for ci in existing_items
            if ci.dish_id != dish.id
        )
        new_dish_qty = min(50, (target_item.quantity + quantity) if target_item else quantity)
        projected_subtotal = other_subtotal + dish.price * new_dish_qty
        _, _, projected_total = calculate_bill(projected_subtotal)
        if projected_total > max_budget:
            db.rollback()
            alternatives = _safe_alternatives_for_user(
                db,
                user,
                restaurant=rest if rest.is_open else None,
                max_price=max_budget,
                limit=5,
            )
            cart = view_cart_service(db, user)
            cart.ok = False
            cart.error_code = "BUDGET_EXCEEDED"
            cart.message = f"Adding '{dish.name}' would bring the total to ₹{projected_total}, exceeding the ₹{max_budget} budget."
            cart.alternatives = alternatives
            return cart

    if target_item:
        new_qty = min(50, target_item.quantity + quantity)
        target_item.quantity = new_qty
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=quantity))

    db.commit()
    return view_cart_service(db, user)


def update_cart_item_service(
    db: Session,
    user: User,
    *,
    dish_id: str,
    quantity: int,
    max_budget: int | None = None,
) -> CartOut:
    norm_id = dish_id.strip().upper()
    item = db.scalar(
        select(CartItem)
        .where(CartItem.user_id == user.id, CartItem.dish_id == norm_id)
        .options(selectinload(CartItem.dish).selectinload(Dish.restaurant))
    )
    if item is None:
        cart = view_cart_service(db, user)
        cart.ok = False
        cart.error_code = "ITEM_NOT_IN_CART"
        cart.message = f"Dish '{norm_id}' is not in your cart."
        return cart
    if quantity <= 0:
        db.delete(item)
    else:
        if quantity > 50:
            cart = view_cart_service(db, user)
            cart.ok = False
            cart.error_code = "INVALID_QUANTITY"
            cart.message = "Maximum quantity per item is 50."
            return cart
        if max_budget is not None:
            all_items = list(
                db.scalars(
                    select(CartItem)
                    .where(CartItem.user_id == user.id)
                    .options(selectinload(CartItem.dish))
                ).all()
            )
            projected_subtotal = sum(
                (item.dish.price * quantity if ci.dish_id == norm_id else ci.dish.price * ci.quantity)
                for ci in all_items
            )
            _, _, projected_total = calculate_bill(projected_subtotal)
            if projected_total > max_budget:
                cart = view_cart_service(db, user)
                cart.ok = False
                cart.error_code = "BUDGET_EXCEEDED"
                cart.message = f"Updating '{item.dish.name}' to quantity {quantity} would bring the total to ₹{projected_total}, exceeding the ₹{max_budget} budget."
                return cart
        item.quantity = quantity
    db.commit()
    return view_cart_service(db, user)


def clear_cart_service(db: Session, user: User) -> CartOut:
    items = list(db.scalars(select(CartItem).where(CartItem.user_id == user.id)).all())
    for item in items:
        db.delete(item)
    db.commit()
    return view_cart_service(db, user)


def preview_order_service(db: Session, user: User, *, max_budget: int | None = None) -> PreviewOrderOut:
    rows = list(
        db.scalars(
            select(CartItem)
            .where(CartItem.user_id == user.id)
            .options(selectinload(CartItem.dish).selectinload(Dish.restaurant))
            .order_by(CartItem.created_at.asc())
        ).all()
    )
    if not rows:
        return PreviewOrderOut(
            ok=False,
            error_code="EMPTY_CART",
            message="Your cart is empty. Add at least one dish before previewing an order.",
            user_budget=user.default_budget,
        )

    rest = rows[0].dish.restaurant
    # Re-validate every single item against all guardrails
    for r in rows:
        safety = check_dish_safety(
            user_diet=user.diet,
            user_allergens=user.allergens or [],
            dish_name=r.dish.name,
            dish_veg_type=r.dish.veg_type,
            jain_friendly=r.dish.jain_friendly,
            dish_allergens=r.dish.allergens or [],
            restaurant_is_open=r.dish.restaurant.is_open,
            restaurant_name=r.dish.restaurant.name,
        )
        if not safety.safe:
            return PreviewOrderOut(
                ok=False,
                error_code=safety.error_code,
                message=" ".join(safety.reasons or ["Cart failed safety validation."]),
                user_budget=user.default_budget,
            )

    cart = view_cart_service(db, user)
    if max_budget is not None and cart.total > max_budget:
        return PreviewOrderOut(
            ok=False,
            error_code="BUDGET_EXCEEDED",
            message=f"Cart total ₹{cart.total} exceeds requested budget of ₹{max_budget}.",
            restaurant_id=rest.id,
            restaurant_name=rest.name,
            items=cart.items,
            subtotal=cart.subtotal,
            delivery_fee=cart.delivery_fee,
            gst=cart.gst,
            total=cart.total,
            user_budget=user.default_budget,
            exceeds_budget=True,
        )
    snapshot = [item.model_dump() for item in cart.items]
    cart_hash = compute_cart_hash(rest.id, snapshot, user.address)
    conf_id = f"conf_{secrets.token_urlsafe(18)}"
    expires_at = utcnow() + timedelta(seconds=settings.confirmation_ttl_seconds)
    high_val = requires_high_value_reconfirm(cart.total)

    conf = OrderConfirmation(
        id=conf_id,
        user_id=user.id,
        restaurant_id=rest.id,
        cart_hash=cart_hash,
        items_snapshot=snapshot,
        subtotal=cart.subtotal,
        delivery_fee=cart.delivery_fee,
        gst=cart.gst,
        total=cart.total,
        eta_minutes=cart.eta_minutes or 25,
        delivery_address=user.address,
        requires_high_value_confirm=high_val,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    msg = (
        f"High-value order warning: Total is ₹{cart.total}, which exceeds ₹{settings.high_value_threshold_inr}. "
        f"Ask the user to explicitly re-confirm this high-value order before calling place_order with confirm_high_value=true."
        if high_val
        else "Order preview ready. Wait for the user's explicit 'yes' before calling place_order with this confirmation_id."
    )

    return PreviewOrderOut(
        ok=True,
        message=msg,
        confirmation_id=conf_id,
        expires_at=expires_at.isoformat(),
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        delivery_address=user.address,
        eta_minutes=cart.eta_minutes,
        items=cart.items,
        subtotal=cart.subtotal,
        delivery_fee=cart.delivery_fee,
        gst=cart.gst,
        total=cart.total,
        user_budget=user.default_budget,
        exceeds_budget=cart.exceeds_budget,
        requires_high_value_confirm=high_val,
        high_value_threshold=settings.high_value_threshold_inr,
    )


def _serialize_order(order: Order, rest_name: str | None = None) -> OrderOut:
    return OrderOut(
        ok=True,
        order_id=order.id,
        status=order.status,
        restaurant_id=order.restaurant_id,
        restaurant_name=rest_name or (order.restaurant.name if order.restaurant else None),
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        gst=order.gst,
        total=order.total,
        items=[
            {
                "dish_id": i.dish_id,
                "dish_name": i.dish_name,
                "veg_type": i.veg_type,
                "unit_price": i.unit_price,
                "quantity": i.quantity,
                "line_total": i.unit_price * i.quantity,
            }
            for i in order.items
        ],
        events=[
            OrderEventOut(
                status=e.status,
                note=e.note,
                timestamp=e.created_at.isoformat(),
            )
            for e in order.events
        ],
        created_at=order.created_at.isoformat(),
        updated_at=order.updated_at.isoformat(),
    )


def place_order_service(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
    max_budget: int | None = None,
) -> OrderOut:
    if not confirmation_id or not confirmation_id.strip():
        return OrderOut(
            ok=False,
            error_code="MISSING_CONFIRMATION_ID",
            message="A valid confirmation_id from preview_order is required to place an order.",
        )

    conf = db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.id == confirmation_id.strip())
        .with_for_update()
    )
    if conf is None or conf.user_id != user.id:
        return OrderOut(
            ok=False,
            error_code="INVALID_CONFIRMATION_ID",
            message="Confirmation id not found or does not belong to this user. Call preview_order first.",
        )

    if conf.used_at is not None:
        return OrderOut(
            ok=False,
            error_code="CONFIRMATION_ALREADY_USED",
            message="This confirmation id has already been used. Call preview_order for a new order.",
        )

    expires_at = conf.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= utcnow():
        return OrderOut(
            ok=False,
            error_code="CONFIRMATION_EXPIRED",
            message="This confirmation id has expired. Call preview_order again to get a fresh one.",
        )

    # Re-check current cart matches preview snapshot to prevent bait-and-switch mutation
    cart = view_cart_service(db, user)
    if not cart.items:
        return OrderOut(
            ok=False,
            error_code="EMPTY_CART",
            message="Your cart is empty. Add items and call preview_order again.",
        )
    current_hash = compute_cart_hash(cart.restaurant_id or "", [i.model_dump() for i in cart.items], user.address)
    if current_hash != conf.cart_hash:
        return OrderOut(
            ok=False,
            error_code="CART_CHANGED_AFTER_PREVIEW",
            message="Your cart or address changed after preview_order. Call preview_order again for a fresh confirmation id.",
        )

    # Re-verify restaurant open + diet + allergens at order placement time
    rest = db.get(Restaurant, conf.restaurant_id)
    if rest is None or not rest.is_open:
        return OrderOut(
            ok=False,
            error_code="RESTAURANT_CLOSED",
            message="This restaurant is closed and cannot accept orders.",
        )

    cart_rows = list(
        db.scalars(
            select(CartItem)
            .where(CartItem.user_id == user.id)
            .options(selectinload(CartItem.dish).selectinload(Dish.restaurant))
        ).all()
    )
    for row in cart_rows:
        safety = check_dish_safety(
            user_diet=user.diet,
            user_allergens=user.allergens or [],
            dish_name=row.dish.name,
            dish_veg_type=row.dish.veg_type,
            jain_friendly=row.dish.jain_friendly,
            dish_allergens=row.dish.allergens or [],
            restaurant_is_open=row.dish.restaurant.is_open,
            restaurant_name=row.dish.restaurant.name,
        )
        if not safety.safe:
            return OrderOut(
                ok=False,
                error_code=safety.error_code,
                message=" ".join(safety.reasons or ["Order blocked by safety guardrails."]),
            )

    # High-value (> ₹2,000) double-confirmation guardrail in code
    if max_budget is not None and conf.total > max_budget:
        return OrderOut(
            ok=False,
            error_code="BUDGET_EXCEEDED",
            message=f"Order total ₹{conf.total} exceeds requested budget of ₹{max_budget}.",
            subtotal=conf.subtotal,
            delivery_fee=conf.delivery_fee,
            gst=conf.gst,
            total=conf.total,
            delivery_address=conf.delivery_address,
            restaurant_id=rest.id,
            restaurant_name=rest.name,
        )

    if (conf.requires_high_value_confirm or requires_high_value_reconfirm(conf.total)) and not confirm_high_value:
        return OrderOut(
            ok=False,
            error_code="HIGH_VALUE_CONFIRMATION_REQUIRED",
            message=(
                f"Order total is ₹{conf.total}, above ₹{settings.high_value_threshold_inr}. "
                "Please explicitly re-confirm this high-value order before placing it "
                "(retry with confirm_high_value=true using the same confirmation_id)."
            ),
            subtotal=conf.subtotal,
            delivery_fee=conf.delivery_fee,
            gst=conf.gst,
            total=conf.total,
            delivery_address=conf.delivery_address,
            restaurant_id=rest.id,
            restaurant_name=rest.name,
        )

    now = utcnow()
    conf.used_at = now

    order = Order(
        id=new_uuid("ord_"),
        user_id=user.id,
        restaurant_id=rest.id,
        confirmation_id=conf.id,
        status="PLACED",
        subtotal=conf.subtotal,
        delivery_fee=conf.delivery_fee,
        gst=conf.gst,
        total=conf.total,
        eta_minutes=conf.eta_minutes,
        # Address is strictly pinned to the snapshot from the authenticated user's profile
        delivery_address=conf.delivery_address,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for item in conf.items_snapshot:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=item["dish_id"],
                dish_name=item["dish_name"],
                veg_type=item["veg_type"],
                unit_price=item["unit_price"],
                quantity=item["quantity"],
            )
        )
    db.add(
        OrderEvent(
            order_id=order.id,
            status="PLACED",
            note=f"Order placed with {rest.name}. Waiting for restaurant acceptance.",
            created_at=now,
        )
    )
    for row in cart_rows:
        db.delete(row)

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
    assert hydrated is not None
    return _serialize_order(hydrated)


STATUS_NOTES = {
    "ACCEPTED": "Restaurant accepted your order and confirmed ingredient availability.",
    "PREPARING": "Chef is preparing your dishes fresh.",
    "OUT_FOR_DELIVERY": "Delivery partner picked up your order and is on the way.",
    "DELIVERED": "Order delivered! Enjoy your meal.",
}


def sync_order_lifecycle(db: Session, order: Order) -> bool:
    """
    Serverless-safe lifecycle catch-up: advances an order through
    PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    based on elapsed time since created_at (used on Vercel where background tasks freeze).
    Returns True if the order status changed.
    """
    if order.status in {"CANCELLED", "DELIVERED"}:
        return False
    step = max(0.05, float(settings.order_sim_step_seconds))
    created = order.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    elapsed = max(0.0, (utcnow() - created).total_seconds())
    target_idx = min(len(ORDER_LIFECYCLE) - 1, int(elapsed // step))
    try:
        cur_idx = ORDER_LIFECYCLE.index(order.status)
    except ValueError:
        return False
    if target_idx <= cur_idx:
        return False

    now = utcnow()
    for idx in range(cur_idx + 1, target_idx + 1):
        st = ORDER_LIFECYCLE[idx]
        event_ts = created + timedelta(seconds=idx * step)
        if event_ts > now:
            event_ts = now
        db.add(
            OrderEvent(
                order_id=order.id,
                status=st,
                note=STATUS_NOTES.get(st, f"Status updated to {st}."),
                created_at=event_ts,
            )
        )
    order.status = ORDER_LIFECYCLE[target_idx]
    order.updated_at = now
    db.commit()
    return True


def track_order_service(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id.strip(), Order.user_id == user.id)
        .options(
            selectinload(Order.items),
            selectinload(Order.events),
            selectinload(Order.restaurant),
        )
    )
    if order is None:
        return OrderOut(
            ok=False,
            error_code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found for this user.",
        )
    if sync_order_lifecycle(db, order):
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id.strip(), Order.user_id == user.id)
            .options(
                selectinload(Order.items),
                selectinload(Order.events),
                selectinload(Order.restaurant),
            )
        )
        assert order is not None
    return _serialize_order(order)


def cancel_order_service(db: Session, user: User, order_id: str) -> OrderOut:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id.strip(), Order.user_id == user.id)
        .options(
            selectinload(Order.items),
            selectinload(Order.events),
            selectinload(Order.restaurant),
        )
    )
    if order is None:
        return OrderOut(
            ok=False,
            error_code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found for this user.",
        )
    if sync_order_lifecycle(db, order):
        db.refresh(order)
    if order.status == "CANCELLED":
        out = _serialize_order(order)
        out.message = "Order is already cancelled."
        return out
    if order.status not in CANCELLABLE_STATUSES:
        out = _serialize_order(order)
        out.ok = False
        out.error_code = "ORDER_NOT_CANCELLABLE"
        out.message = f"Order cannot be cancelled while in status '{order.status}'."
        return out

    now = utcnow()
    order.status = "CANCELLED"
    order.updated_at = now
    db.add(
        OrderEvent(
            order_id=order.id,
            status="CANCELLED",
            note="Order cancelled by user.",
            created_at=now,
        )
    )
    db.commit()
    db.refresh(order)
    hydrated = db.scalar(
        select(Order)
        .where(Order.id == order.id)
        .options(
            selectinload(Order.items),
            selectinload(Order.events),
            selectinload(Order.restaurant),
        )
    )
    assert hydrated is not None
    out = _serialize_order(hydrated)
    out.message = "Order cancelled successfully."
    return out


def list_user_orders_service(db: Session, user: User, limit: int = 20) -> list[OrderOut]:
    orders = list(
        db.scalars(
            select(Order)
            .where(Order.user_id == user.id)
            .options(
                selectinload(Order.items),
                selectinload(Order.events),
                selectinload(Order.restaurant),
            )
            .order_by(Order.created_at.desc())
            .limit(limit)
        ).all()
    )
    changed = False
    for o in orders:
        if sync_order_lifecycle(db, o):
            changed = True
    if changed:
        orders = list(
            db.scalars(
                select(Order)
                .where(Order.user_id == user.id)
                .options(
                    selectinload(Order.items),
                    selectinload(Order.events),
                    selectinload(Order.restaurant),
                )
                .order_by(Order.created_at.desc())
                .limit(limit)
            ).all()
        )
    return [_serialize_order(o) for o in orders]


def get_user_preferences_service(db: Session, user: User) -> dict[str, Any]:
    """G2: Preference memory derived from past orders."""
    orders = list_user_orders_service(db, user, limit=25)
    dish_counts: dict[str, dict[str, Any]] = {}
    rest_counts: dict[str, dict[str, Any]] = {}
    for o in orders:
        if o.status == "CANCELLED":
            continue
        rid = o.restaurant_id or ""
        if rid:
            entry = rest_counts.setdefault(rid, {"restaurant_id": rid, "restaurant_name": o.restaurant_name, "count": 0})
            entry["count"] += 1
        for i in o.items:
            did = i["dish_id"]
            de = dish_counts.setdefault(
                did,
                {
                    "dish_id": did,
                    "dish_name": i["dish_name"],
                    "restaurant_id": rid,
                    "restaurant_name": o.restaurant_name,
                    "count": 0,
                },
            )
            de["count"] += i["quantity"]

    top_dishes = sorted(dish_counts.values(), key=lambda x: -x["count"])[:5]
    top_rests = sorted(rest_counts.values(), key=lambda x: -x["count"])[:5]
    return {
        "order_count": len([o for o in orders if o.status != "CANCELLED"]),
        "favorite_restaurants": top_rests,
        "favorite_dishes": top_dishes,
    }


def get_time_of_day_suggestions(db: Session, user: User) -> dict[str, Any]:
    """Bonus: time-of-day meal suggestions in IST (UTC+5:30)."""
    ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    hour = ist_now.hour
    if 6 <= hour < 11:
        slot = "Breakfast"
        cuisines = ["South Indian", "Healthy"]
        prompt = "Light South Indian breakfast under ₹300"
    elif 11 <= hour < 16:
        slot = "Lunch"
        cuisines = ["Biryani", "North Indian", "South Indian"]
        prompt = "Quick spicy lunch under ₹350 arriving fast"
    elif 16 <= hour < 19:
        slot = "Evening Snacks"
        cuisines = ["Street Food", "Desserts"]
        prompt = "Evening chaat or snack under ₹250"
    elif 19 <= hour < 23:
        slot = "Dinner"
        cuisines = ["North Indian", "Biryani", "Seafood", "Chinese"]
        prompt = "Hearty dinner under ₹450"
    else:
        slot = "Late Night"
        cuisines = ["Street Food", "Biryani", "Desserts"]
        prompt = "Late night comfort food under ₹350"

    res = search_restaurants_service(
        db,
        user,
        city=user.city,
        open_only=True,
        max_price=user.default_budget,
        limit=12,
    )
    suggested = [r for r in res.restaurants if r.cuisine in cuisines][:4] or res.restaurants[:4]
    return {
        "ist_time": ist_now.strftime("%H:%M IST"),
        "meal_slot": slot,
        "suggested_prompt": prompt,
        "restaurants": [r.model_dump() for r in suggested],
    }
