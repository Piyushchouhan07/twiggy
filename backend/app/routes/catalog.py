from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_optional_user
from app.commerce import get_menu_service, get_time_of_day_suggestions, search_restaurants_service
from app.db import get_db
from app.geo import city_coords, normalize_city
from app.models import User
from app.schemas import GetMenuOut, SearchRestaurantsOut

router = APIRouter(prefix="/api", tags=["catalog"])


def _guest_user(city: str | None = None) -> User:
    c = normalize_city(city or "Bengaluru")
    lat, lng = city_coords(c)
    return User(
        id="guest",
        email="guest@twiggy.local",
        name="Guest",
        password_hash="",
        address="",
        city=c,
        lat=lat,
        lng=lng,
        diet="nonveg",
        allergens=[],
        default_budget=1000,
    )


@router.get("/restaurants", response_model=SearchRestaurantsOut)
def list_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    query: str | None = Query(default=None),
    veg_only: bool = Query(default=False),
    jain_only: bool = Query(default=False),
    max_price: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    open_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=120),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> SearchRestaurantsOut:
    active_user = user or _guest_user(city)
    return search_restaurants_service(
        db,
        active_user,
        city=city,
        cuisine=cuisine,
        query=query,
        veg_only=veg_only,
        jain_only=jain_only,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        open_only=open_only,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=GetMenuOut)
def restaurant_menu(
    restaurant_id: str,
    query: str | None = Query(default=None),
    veg_type: str | None = Query(default=None),
    jain_only: bool = Query(default=False),
    max_price: int | None = Query(default=None, ge=1),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    safe_only: bool = Query(default=False),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> GetMenuOut:
    active_user = user or _guest_user()
    result = get_menu_service(
        db,
        active_user,
        restaurant_id,
        query=query,
        veg_type=veg_type,
        jain_only=jain_only,
        max_price=max_price,
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        safe_only=safe_only,
    )
    if not result.ok:
        raise HTTPException(status_code=404, detail=result.message)
    return result


@router.get("/suggestions")
def suggestions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_time_of_day_suggestions(db, user)
