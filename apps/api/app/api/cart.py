"""Cart management and order preview REST endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import to_http_exception
from app.core.db import get_db
from app.core.security import get_current_user
from app.models.entities import User
from app.schemas.dto import (
    AddToCartInput,
    AddToCartOutput,
    CartDTO,
    PreviewOrderOutput,
    UpdateCartItemRequest,
)
from app.services import commerce
from app.services.guardrails import GuardrailError

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartDTO)
async def get_cart(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartDTO:
    return await commerce.view_cart(db, user)


@router.post("/items", response_model=AddToCartOutput)
async def add_cart_item(
    payload: AddToCartInput,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AddToCartOutput:
    try:
        return await commerce.add_to_cart(db, user, dish_id=payload.dish_id, quantity=payload.quantity)
    except GuardrailError as err:
        raise to_http_exception(err) from err


@router.patch("/items/{dish_id}", response_model=CartDTO)
async def update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartDTO:
    try:
        return await commerce.update_cart_item(db, user, dish_id=dish_id, quantity=payload.quantity)
    except GuardrailError as err:
        raise to_http_exception(err) from err


@router.delete("/items/{dish_id}", response_model=CartDTO)
async def remove_cart_item(
    dish_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartDTO:
    try:
        return await commerce.update_cart_item(db, user, dish_id=dish_id, quantity=0)
    except GuardrailError as err:
        raise to_http_exception(err) from err


@router.delete("", response_model=CartDTO)
async def clear_user_cart(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartDTO:
    return await commerce.clear_cart(db, user)


@router.post("/preview", response_model=PreviewOrderOutput)
async def preview_user_order(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreviewOrderOutput:
    try:
        return await commerce.preview_order(db, user)
    except GuardrailError as err:
        raise to_http_exception(err) from err
