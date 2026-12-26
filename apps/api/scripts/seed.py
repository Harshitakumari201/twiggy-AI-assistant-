"""Idempotent seeder for Twiggy Genie (120 restaurants, 3,000 dishes, demo user)."""

import asyncio
import json
import sys
from pathlib import Path

# Allow running directly as `uv run python scripts/seed.py`
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.config import get_settings
from app.core.db import dispose_engine, get_engine, get_session_factory
from app.core.security import hash_password
from app.models.entities import Dish, Restaurant, User
from app.services.guardrails import default_address_for_city, normalize_allergen_list


async def seed_database() -> tuple[int, int, str]:
    settings = get_settings()
    dataset_dir = settings.resolved_dataset_dir
    restaurants_path = dataset_dir / "restaurants.json"
    dishes_path = dataset_dir / "dishes.json"

    if not restaurants_path.exists() or not dishes_path.exists():
        raise FileNotFoundError(
            f"Dataset files not found in {dataset_dir}. Expected restaurants.json and dishes.json."
        )

    restaurants_data = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes_data = json.loads(dishes_path.read_text(encoding="utf-8"))

    engine = get_engine()
    dialect = engine.dialect.name
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert

    session_factory = get_session_factory()
    async with session_factory() as session:
        # Upsert restaurants in exact schema
        if restaurants_data:
            r_stmt = insert_fn(Restaurant).values(restaurants_data)
            r_update_cols = {
                col: getattr(r_stmt.excluded, col)
                for col in (
                    "name",
                    "city",
                    "cuisine",
                    "description",
                    "lat",
                    "lng",
                    "rating",
                    "open_hours",
                    "is_open",
                    "price_band",
                )
            }
            await session.execute(r_stmt.on_conflict_do_update(index_elements=["id"], set_=r_update_cols))

        # Upsert dishes in chunks to stay well under bind-parameter limits
        chunk_size = 500
        for start in range(0, len(dishes_data), chunk_size):
            batch = [
                {
                    "id": d["id"],
                    "restaurant_id": d["restaurant_id"],
                    "name": d["name"],
                    "veg_type": d["veg_type"],
                    "jain_friendly": bool(d["jain_friendly"]),
                    "spice_level": int(d["spice_level"]),
                    "allergens": normalize_allergen_list(d.get("allergens", [])),
                    "price": int(d["price"]),
                    "prep_minutes": int(d["prep_minutes"]),
                    "rating": float(d["rating"]),
                }
                for d in dishes_data[start : start + chunk_size]
            ]
            d_stmt = insert_fn(Dish).values(batch)
            d_update_cols = {
                col: getattr(d_stmt.excluded, col)
                for col in (
                    "restaurant_id",
                    "name",
                    "veg_type",
                    "jain_friendly",
                    "spice_level",
                    "allergens",
                    "price",
                    "prep_minutes",
                    "rating",
                )
            }
            await session.execute(d_stmt.on_conflict_do_update(index_elements=["id"], set_=d_update_cols))

        # Idempotent demo user
        existing_demo = await session.execute(
            select(User).where(User.email == settings.demo_user_email)
        )
        if existing_demo.scalar_one_or_none() is None:
            session.add(
                User(
                    id="usr_demo_twiggy",
                    email=settings.demo_user_email,
                    password_hash=hash_password(settings.demo_user_password),
                    diet="veg",
                    allergens=["peanut"],
                    city="Bengaluru",
                    default_budget=600,
                    address=default_address_for_city("Bengaluru"),
                    is_eval_user=False,
                )
            )

        await session.commit()

        r_count = (await session.execute(select(func.count()).select_from(Restaurant))).scalar_one()
        d_count = (await session.execute(select(func.count()).select_from(Dish))).scalar_one()

    return r_count, d_count, settings.demo_user_email


async def _main() -> None:
    try:
        r_count, d_count, demo_email = await seed_database()
        print(f"Seed complete: {r_count} restaurants, {d_count} dishes, demo user: {demo_email}")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(_main())
