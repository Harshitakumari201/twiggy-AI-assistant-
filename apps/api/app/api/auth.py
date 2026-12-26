"""Authentication and user profile endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.models.entities import User
from app.schemas.dto import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UpdateProfileRequest,
    UserProfileDTO,
)
from app.services.guardrails import default_address_for_city, normalize_allergen_list

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_profile(user: User) -> UserProfileDTO:
    addr = user.address or default_address_for_city(user.city)
    return UserProfileDTO(
        id=user.id,
        email=user.email,
        diet=user.diet,
        allergens=user.allergens or [],
        city=user.city,
        default_budget=user.default_budget,
        address=addr,
        is_eval_user=user.is_eval_user,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> AuthResponse:
    existing = await db.execute(select(User).where(User.email == payload.email.lower().strip()))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "EMAIL_EXISTS", "message": "An account with this email already exists."},
        )

    address = (
        payload.address.model_dump() if payload.address else default_address_for_city(payload.city)
    )
    user = User(
        email=payload.email.lower().strip(),
        password_hash=hash_password(payload.password),
        diet=payload.diet,
        allergens=normalize_allergen_list(payload.allergens),
        city=payload.city.strip() or "Bengaluru",
        default_budget=payload.default_budget,
        address=address,
        is_eval_user=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id, extra_claims={"diet": user.diet, "city": user.city})
    return AuthResponse(token=token, user=_to_profile(user))


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> AuthResponse:
    result = await db.execute(select(User).where(User.email == payload.email.lower().strip()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
        )

    token = create_access_token(user.id, extra_claims={"diet": user.diet, "city": user.city})
    return AuthResponse(token=token, user=_to_profile(user))


@router.get("/me", response_model=UserProfileDTO)
async def get_me(user: User = Depends(get_current_user)) -> UserProfileDTO:
    return _to_profile(user)


@router.patch("/me", response_model=UserProfileDTO)
async def update_me(
    payload: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileDTO:
    if payload.diet is not None:
        user.diet = payload.diet
    if payload.allergens is not None:
        user.allergens = normalize_allergen_list(payload.allergens)
    if payload.city is not None:
        user.city = payload.city.strip() or user.city
        if payload.address is None:
            user.address = default_address_for_city(user.city)
    if payload.default_budget is not None:
        user.default_budget = payload.default_budget
    if payload.address is not None:
        user.address = payload.address.model_dump()

    await db.commit()
    await db.refresh(user)
    return _to_profile(user)
