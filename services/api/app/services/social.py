"""Rattachement d'un compte de publication.

Sans compte relie, la publication ne peut rien faire : c'est la piece qui
relie l'utilisateur de Noor Studio a son compte TikTok.

Deux points de securite :

- Le jeton n'est jamais stocke en clair. Il est chiffre avec la cle
  dediee (distincte de celle des sessions) et dechiffre au moment de
  l'appel, jamais renvoye a l'interface.
- Un jeton TikTok dure 24 h. Le jeton de rafraichissement est donc
  indispensable : sans lui, publier le lendemain echouerait, et
  l'utilisateur devrait relier son compte chaque jour.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_token, encrypt_token
from app.models.enums import SocialPlatform
from app.models.social_account import SocialAccount

logger = logging.getLogger(__name__)
settings = get_settings()

AUTHORIZE_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"  # noqa: S105 (URL, pas un secret)
USER_INFO_URL = "https://open.tiktokapis.com/v2/user/info/"

# `video.publish` est la portee de la publication directe ; `user.info.basic`
# sert uniquement a afficher a l'utilisateur quel compte il vient de relier.
SCOPES = "user.info.basic,video.publish"

# On rafraichit avant l'echeance : un jeton qui expire pendant l'envoi
# ferait echouer une publication deja commencee.
REFRESH_MARGIN = timedelta(minutes=10)


class LinkError(Exception):
    """Le rattachement a echoue."""


@dataclass(frozen=True, slots=True)
class LinkedProfile:
    """Ce que TikTok nous dit du compte relie."""

    account_id: str
    handle: str | None
    access_token: str
    refresh_token: str | None
    expires_in: int
    scopes: str


def is_configured() -> bool:
    """Vrai si ce serveur sait parler a TikTok."""
    return bool(settings.tiktok_client_key and settings.tiktok_client_secret)


def authorize_url(*, redirect_uri: str, state: str) -> str:
    """URL vers laquelle envoyer l'utilisateur pour qu'il autorise l'acces."""
    params = httpx.QueryParams(
        {
            "client_key": settings.tiktok_client_key,
            "scope": SCOPES,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{params}"


async def exchange_code(*, code: str, redirect_uri: str) -> LinkedProfile:
    """Echange le code d'autorisation contre un jeton, puis lit le profil."""
    if not is_configured():
        raise LinkError("Le rattachement TikTok n'est pas configuré sur ce serveur.")

    async with httpx.AsyncClient(timeout=30.0) as client:
        token = await _post_token(
            client,
            {
                "client_key": settings.tiktok_client_key,
                "client_secret": settings.tiktok_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
        )
        handle = await _read_handle(client, token["access_token"])

    open_id = token.get("open_id")
    if not open_id:
        raise LinkError("TikTok n'a pas renvoyé d'identifiant de compte.")

    return LinkedProfile(
        account_id=str(open_id),
        handle=handle,
        access_token=str(token["access_token"]),
        refresh_token=token.get("refresh_token"),
        expires_in=int(token.get("expires_in", 86400)),
        scopes=str(token.get("scope", SCOPES)),
    )


async def _post_token(client: httpx.AsyncClient, data: dict[str, Any]) -> dict[str, Any]:
    try:
        response = await client.post(
            TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except httpx.HTTPError as error:
        raise LinkError(f"TikTok est injoignable : {error}") from error

    body: dict[str, Any] = response.json()
    if response.status_code >= 400 or "access_token" not in body:
        # `error_description` est le champ d'erreur du flux OAuth de TikTok.
        reason = body.get("error_description") or body.get("error") or response.text[:200]
        raise LinkError(f"TikTok a refusé le rattachement : {reason}")
    return body


async def _read_handle(client: httpx.AsyncClient, access_token: str) -> str | None:
    """Nom affichable du compte. Son absence n'empeche pas le rattachement."""
    try:
        response = await client.get(
            USER_INFO_URL,
            params={"fields": "open_id,display_name"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        data = response.json().get("data", {}).get("user", {})
    except (httpx.HTTPError, ValueError):
        logger.warning("Nom du compte TikTok illisible ; rattachement poursuivi.")
        return None
    name = data.get("display_name")
    return str(name) if name else None


async def link(
    session: AsyncSession,
    *,
    user_id: Any,
    platform: SocialPlatform,
    profile: LinkedProfile,
) -> SocialAccount:
    """Enregistre ou met a jour le compte relie.

    Relier a nouveau le meme compte remplace les jetons au lieu de creer
    un doublon : c'est ce que fait l'utilisateur quand son acces a expire.
    """
    existing = await session.execute(
        select(SocialAccount).where(
            SocialAccount.platform == platform,
            SocialAccount.platform_account_id == profile.account_id,
        )
    )
    account = existing.scalar_one_or_none()

    if account is not None and account.user_id != user_id:
        raise LinkError(
            "Ce compte TikTok est déjà relié à un autre utilisateur de Noor Studio."
        )

    if account is None:
        account = SocialAccount(
            user_id=user_id,
            platform=platform,
            platform_account_id=profile.account_id,
        )
        session.add(account)

    account.handle = profile.handle
    account.access_token_encrypted = encrypt_token(profile.access_token)
    account.refresh_token_encrypted = (
        encrypt_token(profile.refresh_token) if profile.refresh_token else None
    )
    account.token_expires_at = datetime.now(UTC) + timedelta(seconds=profile.expires_in)
    account.scopes = profile.scopes
    await session.flush()
    return account


async def unlink(session: AsyncSession, *, account: SocialAccount) -> None:
    """Retire le compte. Les jetons disparaissent avec lui."""
    await session.delete(account)
    await session.flush()


async def list_accounts(session: AsyncSession, *, user_id: Any) -> list[SocialAccount]:
    result = await session.execute(
        select(SocialAccount)
        .where(SocialAccount.user_id == user_id)
        .order_by(SocialAccount.created_at)
    )
    return list(result.scalars().all())


async def usable_token(session: AsyncSession, *, account: SocialAccount) -> str:
    """Jeton valide pour appeler l'API, rafraichi si besoin.

    Appele juste avant un envoi : c'est le seul endroit qui decide si le
    jeton courant tient encore.
    """
    fresh_enough = (
        account.token_expires_at is None
        or account.token_expires_at - REFRESH_MARGIN > datetime.now(UTC)
    )
    if fresh_enough:
        token = decrypt_token(account.access_token_encrypted)
        if token:
            return token

    refresh = (
        decrypt_token(account.refresh_token_encrypted)
        if account.refresh_token_encrypted
        else None
    )
    if not refresh:
        raise LinkError(
            "L'accès à ce compte TikTok a expiré et ne peut pas être renouvelé. "
            "Reliez-le à nouveau."
        )

    async with httpx.AsyncClient(timeout=30.0) as client:
        token_data = await _post_token(
            client,
            {
                "client_key": settings.tiktok_client_key,
                "client_secret": settings.tiktok_client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh,
            },
        )

    account.access_token_encrypted = encrypt_token(token_data["access_token"])
    if token_data.get("refresh_token"):
        account.refresh_token_encrypted = encrypt_token(token_data["refresh_token"])
    account.token_expires_at = datetime.now(UTC) + timedelta(
        seconds=int(token_data.get("expires_in", 86400))
    )
    await session.flush()
    logger.info("Jeton TikTok renouvelé pour le compte %s.", account.id)
    return str(token_data["access_token"])
