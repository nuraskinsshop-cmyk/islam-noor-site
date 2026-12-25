"""Comptes de publication reliés."""

import secrets
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.security import (
    OAUTH_STATE_COOKIE_NAME,
    OAUTH_STATE_MAX_AGE_SECONDS,
    cookie_params,
    create_oauth_state,
    read_oauth_state,
)
from app.models.enums import SocialPlatform
from app.models.social_account import SocialAccount
from app.services import social

settings = get_settings()
router = APIRouter(prefix="/comptes", tags=["comptes"])


class AccountPublic(BaseModel):
    """Ce qu'on montre d'un compte relié. Jamais le jeton."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    platform: SocialPlatform
    handle: str | None
    scopes: str | None
    token_expires_at: datetime | None
    is_token_expired: bool


class AccountsPublic(BaseModel):
    accounts: list[AccountPublic]
    tiktok_configured: bool


def _redirect_uri() -> str:
    return f"{settings.public_api_url}{settings.api_prefix}/comptes/tiktok/retour"


def _back_to_app(fragment: str) -> RedirectResponse:
    return RedirectResponse(
        url=f"{settings.frontend_url}/reglages?{fragment}",
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )


@router.get("", response_model=AccountsPublic)
async def read(user: CurrentUser, session: SessionDep) -> AccountsPublic:
    accounts = await social.list_accounts(session, user_id=user.id)
    return AccountsPublic(
        accounts=[AccountPublic.model_validate(a) for a in accounts],
        tiktok_configured=social.is_configured(),
    )


@router.get("/tiktok/lier", response_class=RedirectResponse)
async def start_link(user: CurrentUser, response: Response) -> RedirectResponse:
    """Envoie l'utilisateur autoriser Noor Studio sur TikTok.

    L'identifiant de l'utilisateur voyage dans l'état signé : au retour,
    TikTok ne nous dit pas qui a cliqué, et se fier au cookie de session
    seul exposerait au détournement de requête.
    """
    if not social.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Le rattachement TikTok n'est pas configuré sur ce serveur.",
        )

    state = create_oauth_state(
        {"user": str(user.id), "nonce": secrets.token_urlsafe(24), "usage": "lien-tiktok"}
    )
    redirect = RedirectResponse(
        url=social.authorize_url(redirect_uri=_redirect_uri(), state=state),
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    redirect.set_cookie(
        OAUTH_STATE_COOKIE_NAME, state, max_age=OAUTH_STATE_MAX_AGE_SECONDS, **cookie_params()
    )
    return redirect


@router.get("/tiktok/retour", response_class=RedirectResponse)
async def finish_link(
    session: SessionDep,
    state: Annotated[str, Query()],
    code: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
    noor_oauth_state: Annotated[str | None, Cookie(alias=OAUTH_STATE_COOKIE_NAME)] = None,
) -> RedirectResponse:
    """Retour de TikTok : vérifie l'état, échange le code, enregistre."""
    if error:
        return _back_to_app("erreur=refus")

    # L'état doit être signé par nous, et identique à celui du cookie :
    # l'un prouve l'origine, l'autre qu'il s'agit bien du même navigateur.
    payload = read_oauth_state(state)
    if payload is None or payload.get("usage") != "lien-tiktok" or state != noor_oauth_state:
        return _back_to_app("erreur=etat")
    if not code:
        return _back_to_app("erreur=code")

    try:
        profile = await social.exchange_code(code=code, redirect_uri=_redirect_uri())
        await social.link(
            session,
            user_id=uuid.UUID(str(payload["user"])),
            platform=SocialPlatform.TIKTOK,
            profile=profile,
        )
        await session.commit()
    except social.LinkError:
        return _back_to_app("erreur=echange")

    redirect = _back_to_app("relie=tiktok")
    redirect.delete_cookie(OAUTH_STATE_COOKIE_NAME, **cookie_params())
    return redirect


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(account_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Retire un compte relié. Le filtre sur le propriétaire est en base."""
    result = await session.execute(
        select(SocialAccount).where(
            SocialAccount.id == account_id, SocialAccount.user_id == user.id
        )
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Compte introuvable.")

    await social.unlink(session, account=account)
    await session.commit()
