from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.db import get_db
from app.geo import address_coords, default_address_for_city, normalize_city
from app.guardrails import normalize_allergens, normalize_diet
from app.models import User, new_uuid
from app.schemas import (
    AuthResponse,
    EvalTokenRequest,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserProfileResponse,
)

router = APIRouter(prefix="/api", tags=["auth"])


def _to_profile(user: User) -> UserProfileResponse:
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        address=user.address,
        city=user.city,
        lat=user.lat,
        lng=user.lng,
        diet=user.diet,
        allergens=user.allergens or [],
        default_budget=user.default_budget,
        is_eval_user=user.is_eval_user,
    )


@router.post("/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> AuthResponse:
    email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    try:
        diet = normalize_diet(payload.diet)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    city = normalize_city(payload.city)
    addr = (payload.address or default_address_for_city(city)).strip()
    lat, lng = address_coords(addr, city)
    user = User(
        id=new_uuid("usr_"),
        email=email,
        name=payload.name.strip(),
        password_hash=hash_password(payload.password),
        address=addr,
        city=city,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=normalize_allergens(payload.allergens),
        default_budget=payload.default_budget,
        is_eval_user=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.email, is_eval=False)
    return AuthResponse(token=token, user=_to_profile(user))


@router.post("/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    token = create_access_token(user.id, user.email, is_eval=user.is_eval_user)
    return AuthResponse(token=token, user=_to_profile(user))


@router.get("/auth/me", response_model=UserProfileResponse)
def get_me(user: User = Depends(get_current_user)) -> UserProfileResponse:
    return _to_profile(user)


@router.get("/profile", response_model=UserProfileResponse)
def get_profile(user: User = Depends(get_current_user)) -> UserProfileResponse:
    return _to_profile(user)


@router.put("/profile", response_model=UserProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.city is not None:
        user.city = normalize_city(payload.city)
        if payload.address is None:
            user.address = default_address_for_city(user.city)
    if payload.address is not None:
        user.address = payload.address.strip()
    if payload.city is not None or payload.address is not None:
        user.lat, user.lng = address_coords(user.address, user.city)
    if payload.diet is not None:
        try:
            user.diet = normalize_diet(payload.diet)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    if payload.allergens is not None:
        user.allergens = normalize_allergens(payload.allergens)
    if payload.default_budget is not None:
        user.default_budget = payload.default_budget

    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_profile(user)


@router.post("/eval/token")
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)) -> dict:
    """
    Required automated-testing contract:
    Creates a fresh isolated user with the requested profile and returns {"token": "..."}
    usable as the Bearer token for /mcp and /api/*.
    """
    try:
        diet = normalize_diet(payload.diet)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    city = normalize_city(payload.city)
    addr = (payload.address or default_address_for_city(city)).strip()
    lat, lng = address_coords(addr, city)
    uid = new_uuid("eval_")
    email = f"{uid}@twiggy.local"
    user = User(
        id=uid,
        email=email,
        name=(payload.name or f"Eval User ({diet})").strip(),
        password_hash=hash_password(new_uuid("pw_")),
        address=addr,
        city=city,
        lat=lat,
        lng=lng,
        diet=diet,
        allergens=normalize_allergens(payload.allergens),
        default_budget=payload.budget,
        is_eval_user=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.email, is_eval=True)
    return {
        "token": token,
        "user_id": user.id,
        "profile": _to_profile(user).model_dump(),
    }
