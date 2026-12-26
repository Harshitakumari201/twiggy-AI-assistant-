"""Restaurant search and menu browsing REST endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import to_http_exception
from app.core.db import get_db
from app.core.security import get_current_user
from app.models.entities import User
from app.schemas.dto import DietType, GetMenuOutput, SearchRestaurantsOutput
from app.services import commerce
from app.services.guardrails import GuardrailError

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("", response_model=SearchRestaurantsOutput)
async def list_restaurants(
    query: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    max_price: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_mins: int | None = Query(default=None, gt=0),
    city: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchRestaurantsOutput:
    return await commerce.search_restaurants(
        db,
        user,
        query=query,
        cuisine=cuisine,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_mins=max_eta_mins,
        city=city,
    )


@router.get("/{restaurant_id}/menu", response_model=GetMenuOutput)
async def get_restaurant_menu(
    restaurant_id: str,
    diet_filter: DietType | None = Query(default=None),
    max_price: int | None = Query(default=None, gt=0),
    spice_level: int | None = Query(default=None, ge=0, le=5),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GetMenuOutput:
    try:
        return await commerce.get_menu(
            db,
            user,
            restaurant_id=restaurant_id,
            diet_filter=diet_filter,
            max_price=max_price,
            spice_level=spice_level,
        )
    except GuardrailError as err:
        raise to_http_exception(err) from err
