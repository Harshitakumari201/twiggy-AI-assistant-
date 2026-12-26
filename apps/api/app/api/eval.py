"""Required eval token endpoint creating fresh isolated users per request."""

from secrets import token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import create_access_token, hash_password
from app.models.entities import User
from app.schemas.dto import EvalTokenRequest, EvalTokenResponse, UserProfileDTO
from app.services.guardrails import default_address_for_city, normalize_allergen_list

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
async def create_eval_token(
    payload: EvalTokenRequest,
    db: AsyncSession = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh isolated eval user in PostgreSQL and return a JWT bearer token."""
    uid = uuid4().hex
    city = payload.city.strip() or "Bengaluru"
    normalized_allergens = normalize_allergen_list(payload.allergens)
    user = User(
        id=f"usr_eval_{uid}",
        email=f"eval_{uid}@twiggy.eval",
        password_hash=hash_password(token_urlsafe(18)),
        diet=payload.diet,
        allergens=normalized_allergens,
        city=city,
        default_budget=payload.budget,
        address=default_address_for_city(city),
        is_eval_user=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(
        user.id,
        extra_claims={
            "diet": user.diet,
            "city": user.city,
            "is_eval_user": True,
        },
    )
    return EvalTokenResponse(
        token=token,
        user=UserProfileDTO(
            id=user.id,
            email=user.email,
            diet=user.diet,
            allergens=user.allergens or [],
            city=user.city,
            default_budget=user.default_budget,
            address=user.address,
            is_eval_user=True,
        ),
    )
