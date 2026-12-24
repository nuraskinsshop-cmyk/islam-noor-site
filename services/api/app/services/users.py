"""Acces aux comptes utilisateurs et aux identites de connexion."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AuthProvider
from app.models.user import OAuthIdentity, User


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == email.lower()))
    return result.scalar_one_or_none()


async def resolve_or_create_user(
    session: AsyncSession,
    *,
    provider: AuthProvider,
    provider_account_id: str,
    email: str,
    display_name: str,
    avatar_url: str | None = None,
) -> User:
    """Resout le compte derriere une connexion OAuth, en le creant si besoin.

    Trois cas, dans cet ordre :
    1. L'identite est deja connue : on renvoie son compte.
    2. L'adresse existe deja (connexion via un autre fournisseur) : on rattache
       la nouvelle identite au compte existant plutot que de le dupliquer.
    3. Compte inconnu : creation.
    """
    email = email.lower()

    existing_identity = await session.execute(
        select(OAuthIdentity).where(
            OAuthIdentity.provider == provider,
            OAuthIdentity.provider_account_id == provider_account_id,
        )
    )
    identity = existing_identity.scalar_one_or_none()
    if identity is not None:
        user = await session.get(User, identity.user_id)
        if user is not None:
            return user

    user = await get_user_by_email(session, email)
    if user is None:
        user = User(email=email, display_name=display_name, avatar_url=avatar_url)
        session.add(user)
        await session.flush()
    elif avatar_url and not user.avatar_url:
        user.avatar_url = avatar_url

    session.add(
        OAuthIdentity(
            user_id=user.id,
            provider=provider,
            provider_account_id=provider_account_id,
            provider_email=email,
        )
    )
    await session.flush()
    return user
