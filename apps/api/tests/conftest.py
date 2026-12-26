"""Shared pytest fixtures seeding the real twiggy_genie_v1 dataset into an isolated DB."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import Base, configure_database, dispose_engine, get_engine, get_session_factory
from app.core.security import create_access_token, hash_password
from app.models.entities import Dish, Restaurant, User
from app.services.guardrails import default_address_for_city, normalize_allergen_list

DATASET_DIR = Path(__file__).resolve().parents[3] / "data" / "twiggy_genie_v1"


@pytest_asyncio.fixture
async def test_db(tmp_path: Path) -> AsyncGenerator[AsyncSession, None]:
    """Isolated per-test async database seeded with all 120 restaurants and 3,000 dishes."""
    db_file = tmp_path / "test_twiggy.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    configure_database(db_url)
    get_settings.cache_clear()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    restaurants = json.loads((DATASET_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATASET_DIR / "dishes.json").read_text(encoding="utf-8"))

    factory = get_session_factory()
    async with factory() as session:
        session.add_all([Restaurant(**r) for r in restaurants])
        session.add_all(
            [
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"],
                    jain_friendly=bool(d["jain_friendly"]),
                    spice_level=int(d["spice_level"]),
                    allergens=normalize_allergen_list(d.get("allergens", [])),
                    price=int(d["price"]),
                    prep_minutes=int(d["prep_minutes"]),
                    rating=float(d["rating"]),
                )
                for d in dishes
            ]
        )
        await session.commit()

    async with factory() as session:
        yield session

    await dispose_engine()


@pytest_asyncio.fixture
async def client(test_db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """HTTPX AsyncClient targeting the FastAPI app backed by test_db."""
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def create_user_and_token(
    session: AsyncSession,
    *,
    email: str,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
) -> tuple[User, str]:
    user = User(
        email=email,
        password_hash=hash_password("test-pass"),
        diet=diet,
        allergens=normalize_allergen_list(allergens or []),
        city=city,
        default_budget=budget,
        address=default_address_for_city(city),
        is_eval_user=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    token = create_access_token(user.id)
    return user, token


async def find_dish(
    session: AsyncSession,
    *,
    is_open: bool = True,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    contains_allergen: str | None = None,
    no_allergens: bool = False,
    min_price: int | None = None,
    restaurant_id: str | None = None,
    exclude_restaurant_id: str | None = None,
) -> Dish:
    stmt = select(Dish).join(Restaurant).where(Restaurant.is_open == is_open)
    if veg_type is not None:
        stmt = stmt.where(Dish.veg_type == veg_type)
    if jain_friendly is not None:
        stmt = stmt.where(Dish.jain_friendly == jain_friendly)
    if min_price is not None:
        stmt = stmt.where(Dish.price >= min_price)
    if restaurant_id is not None:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id)
    if exclude_restaurant_id is not None:
        stmt = stmt.where(Dish.restaurant_id != exclude_restaurant_id)

    dishes = (await session.execute(stmt)).scalars().all()
    for dish in dishes:
        allergens = dish.allergens or []
        if no_allergens and allergens:
            continue
        if contains_allergen and contains_allergen not in allergens:
            continue
        return dish
    raise AssertionError("No matching dish found in dataset for test predicate")
