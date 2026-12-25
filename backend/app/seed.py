from __future__ import annotations

import json
from pathlib import Path
from sqlalchemy import select

from app.auth import hash_password
from app.config import settings
from app.db import SessionLocal, init_db
from app.geo import city_coords, default_address_for_city
from app.models import Dish, Order, OrderEvent, OrderItem, Restaurant, User, new_uuid, utcnow


def seed_database() -> dict[str, int]:
    init_db()
    data_dir = Path(settings.data_dir)
    restaurants_raw = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes_raw = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))

    inserted_restaurants = 0
    inserted_dishes = 0

    with SessionLocal() as db:
        existing_rests = {r.id: r for r in db.scalars(select(Restaurant)).all()}
        for r in restaurants_raw:
            obj = existing_rests.get(r["id"])
            if obj is None:
                db.add(Restaurant(**r))
                inserted_restaurants += 1
            else:
                for k, v in r.items():
                    setattr(obj, k, v)
        db.flush()

        existing_dishes = {d.id: d for d in db.scalars(select(Dish)).all()}
        for d in dishes_raw:
            obj = existing_dishes.get(d["id"])
            if obj is None:
                db.add(Dish(**d))
                inserted_dishes += 1
            else:
                for k, v in d.items():
                    setattr(obj, k, v)

        # Seed a friendly demo account with 1 delivered past order (showcases G2 preference memory)
        demo_email = "demo@twiggy.ai"
        demo_user = db.scalar(select(User).where(User.email == demo_email))
        if demo_user is None:
            lat, lng = city_coords("Bengaluru")
            demo_user = User(
                id="usr_demo_twiggy",
                email=demo_email,
                name="Ananya Rao",
                password_hash=hash_password("twiggy123"),
                address=default_address_for_city("Bengaluru"),
                city="Bengaluru",
                lat=lat,
                lng=lng,
                diet="veg",
                allergens=["peanut"],
                default_budget=500,
                is_eval_user=False,
            )
            db.add(demo_user)
            db.flush()

            # Past delivered order at R001 with D0001 Mysore Masala Dosa (veg, no peanut)
            past_order = Order(
                id="ord_demo_past_001",
                user_id=demo_user.id,
                restaurant_id="R001",
                confirmation_id="conf_demo_seed_001",
                status="DELIVERED",
                subtotal=343,
                delivery_fee=0,
                gst=0,
                total=343,
                eta_minutes=22,
                delivery_address=demo_user.address,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            db.add(past_order)
            db.flush()
            db.add(
                OrderItem(
                    order_id=past_order.id,
                    dish_id="D0001",
                    dish_name="Mysore Masala Dosa",
                    veg_type="veg",
                    unit_price=343,
                    quantity=1,
                )
            )
            for st, note in [
                ("PLACED", "Order placed with Chaat Hub 1."),
                ("ACCEPTED", "Restaurant accepted your order."),
                ("PREPARING", "Preparing Mysore Masala Dosa fresh."),
                ("OUT_FOR_DELIVERY", "On the way to Indiranagar."),
                ("DELIVERED", "Delivered! Enjoy your meal."),
            ]:
                db.add(OrderEvent(order_id=past_order.id, status=st, note=note, created_at=utcnow()))

        db.commit()

    return {
        "restaurants_total": len(restaurants_raw),
        "restaurants_inserted": inserted_restaurants,
        "dishes_total": len(dishes_raw),
        "dishes_inserted": inserted_dishes,
    }


if __name__ == "__main__":
    stats = seed_database()
    print(f"Seed complete: {stats}")
