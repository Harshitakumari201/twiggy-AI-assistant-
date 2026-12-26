"""Async SQLAlchemy 2.0 database engine and session management."""

from collections.abc import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def normalize_async_database_url(url: str) -> str:
    """Normalize standard postgres:// or postgresql:// URLs (e.g. Neon/Supabase) for asyncpg.

    - Converts postgres:// and postgresql:// -> postgresql+asyncpg://
    - Converts sslmode=require -> ssl=require (asyncpg does not accept sslmode)
    - Drops channel_binding (unsupported kwarg in asyncpg)
    """
    raw = (url or "").strip()
    if raw.startswith("sqlite"):
        return raw
    if raw.startswith("postgres://"):
        raw = "postgresql+asyncpg://" + raw[len("postgres://") :]
    elif raw.startswith("postgresql://"):
        raw = "postgresql+asyncpg://" + raw[len("postgresql://") :]

    parts = urlsplit(raw)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    new_pairs: list[tuple[str, str]] = []
    has_ssl = False
    for k, v in query_pairs:
        kl = k.lower()
        if kl == "channel_binding":
            continue
        if kl == "sslmode":
            if v.lower() in {"require", "verify-ca", "verify-full"}:
                new_pairs.append(("ssl", "require"))
                has_ssl = True
            elif v.lower() == "disable":
                new_pairs.append(("ssl", "disable"))
                has_ssl = True
            continue
        if kl == "ssl":
            has_ssl = True
        new_pairs.append((k, v))

    # Keep Neon/Supabase SSL explicit if already provided
    _ = has_ssl
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(new_pairs), parts.fragment))


def normalize_sync_database_url(url: str) -> str:
    """Normalize a database URL for psycopg3 sync connections (LangGraph checkpointer)."""
    raw = (url or "").strip()
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://") :]
    elif raw.startswith("postgresql+asyncpg://"):
        raw = "postgresql://" + raw[len("postgresql+asyncpg://") :]

    parts = urlsplit(raw)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    new_pairs: list[tuple[str, str]] = []
    for k, v in query_pairs:
        if k.lower() == "channel_binding":
            continue
        if k.lower() == "ssl":
            new_pairs.append(("sslmode", "require" if v.lower() == "require" else v))
            continue
        new_pairs.append((k, v))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(new_pairs), parts.fragment))


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = normalize_async_database_url(settings.database_url)
        kwargs: dict = {"echo": False, "pool_pre_ping": True}
        if db_url.startswith("sqlite"):
            kwargs = {"echo": False}
        _engine = create_async_engine(db_url, **kwargs)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


def configure_database(database_url: str) -> None:
    """Reconfigure engine and session factory (used by tests)."""
    global _engine, _session_factory
    db_url = normalize_async_database_url(database_url)
    kwargs: dict = {"echo": False, "pool_pre_ping": True}
    if db_url.startswith("sqlite"):
        kwargs = {"echo": False}
    _engine = create_async_engine(db_url, **kwargs)
    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        yield session
