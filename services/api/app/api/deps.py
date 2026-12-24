"""Dependances communes aux routes HTTP."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_session
from app.core.ratelimit import Limit, consume
from app.core.security import SESSION_COOKIE_NAME, read_session_token
from app.models.user import User
from app.services.users import get_user_by_id

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    session: SessionDep,
    noor_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> User:
    """Resout l'utilisateur du cookie de session, ou refuse la requete."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Session absente ou invalide."
    )
    if not noor_session:
        raise unauthorized

    user_id = read_session_token(noor_session)
    if user_id is None:
        raise unauthorized

    user = await get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise unauthorized

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


_redis: Redis | None = None


async def get_redis() -> Redis:
    """Connexion Redis partagee par les requetes du processus."""
    global _redis
    if _redis is None:
        _redis = Redis.from_url(str(get_settings().redis_url), decode_responses=True)
    return _redis


async def close_redis() -> None:
    """Ferme la connexion a l'arret ; appelee par le cycle de vie de l'API."""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


RedisDep = Annotated[Redis, Depends(get_redis)]


def rate_limited(limit: Limit, scope: str) -> Callable[..., Awaitable[None]]:
    """Dependance qui refuse une action trop frequente, par utilisateur.

    La cle porte l'identifiant de l'utilisateur, pas son adresse IP : la
    limite suit le compte, et un reseau partage n'est pas puni pour un seul
    de ses usagers.
    """

    async def check(user: CurrentUser, redis: RedisDep) -> None:
        verdict = await consume(redis, key=f"{scope}:{user.id}", limit=limit)
        if not verdict.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Trop de demandes ({limit.label}). "
                    f"Réessayez dans {verdict.retry_after} s."
                ),
                headers={"Retry-After": str(verdict.retry_after)},
            )

    return check
