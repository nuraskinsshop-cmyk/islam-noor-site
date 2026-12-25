"""Fixtures de test.

Les tests tournent contre un vrai PostgreSQL : le schema utilise des types et
des contraintes specifiques a Postgres, un SQLite en memoire ne prouverait rien.
Demarrez la base avec `docker compose -f infra/docker-compose.yml up db`.
"""

import os
import uuid
from collections.abc import AsyncIterator

import pytest

os.environ.setdefault("SESSION_SECRET", "secret-de-test-suffisamment-long-pour-passer")
os.environ.setdefault("TOKEN_ENCRYPTION_KEY", "4Ej1aYQvK9mWx2pZ8nB7cR0tL5sH3dG6uF1iO9kT2vA=")
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://noor:noor@127.0.0.1:5432/noor_test"
)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")

import httpx  # noqa: E402
from asgi_lifespan import LifespanManager  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.core.database import Base, SessionFactory, engine  # noqa: E402
from app.core.security import SESSION_COOKIE_NAME, create_session_token  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import AuthProvider  # noqa: E402
from app.models.project import Project  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.projects import create_project  # noqa: E402
from app.services.users import resolve_or_create_user  # noqa: E402

API = "/api/v1"


@pytest.fixture(scope="session", autouse=True)
async def schema() -> AsyncIterator[None]:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    """Chaque test part d'une base vide : aucun ordre d'execution implicite."""
    yield
    async with SessionFactory() as session:
        from sqlalchemy import text

        await session.execute(text("TRUNCATE users, sources CASCADE"))
        await session.commit()


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as db_session:
        yield db_session


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


async def make_user(session: AsyncSession, *, email: str, account_id: str) -> User:
    user = await resolve_or_create_user(
        session,
        provider=AuthProvider.GOOGLE,
        provider_account_id=account_id,
        email=email,
        display_name=email.split("@")[0],
    )
    await session.commit()
    return user


async def make_project(
    session: AsyncSession,
    *,
    owner_id: uuid.UUID,
    idea: str,
    language: str = "fr",
    duration: int = 45,
) -> Project:
    project = await create_project(
        session,
        owner_id=owner_id,
        title=None,
        idea=idea,
        language=language,
        target_duration_seconds=duration,
    )
    await session.commit()
    return project


def cookies_for(user: User) -> dict[str, str]:
    """En-tete Cookie d'une session valide.

    Passe en en-tete plutot qu'en `cookies=` : httpx deprecie les cookies
    par requete, dont la persistance est ambigue.
    """
    return {"Cookie": f"{SESSION_COOKIE_NAME}={create_session_token(user.id)}"}
