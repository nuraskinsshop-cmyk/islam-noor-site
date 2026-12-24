"""Dependances communes aux routes HTTP."""

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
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
