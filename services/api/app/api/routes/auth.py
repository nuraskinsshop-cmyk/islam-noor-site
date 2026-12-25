"""Connexion, deconnexion et profil courant."""

import secrets
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.security import (
    OAUTH_STATE_COOKIE_NAME,
    OAUTH_STATE_MAX_AGE_SECONDS,
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    cookie_params,
    create_oauth_state,
    create_session_token,
    read_oauth_state,
)
from app.models.enums import AuthProvider
from app.schemas.user import UserPublic
from app.services import oauth
from app.services.users import resolve_or_create_user

settings = get_settings()
router = APIRouter(prefix="/auth")


def _redirect_uri(provider: AuthProvider) -> str:
    return f"{settings.public_api_url}{settings.api_prefix}/auth/{provider.value}/callback"


@router.get("/{provider}/login", response_class=RedirectResponse)
async def login(provider: AuthProvider, response: Response) -> RedirectResponse:
    """Demarre le flux OAuth et pose l'etat anti-CSRF en cookie signe."""
    config = oauth.PROVIDERS[provider]
    if not config.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"La connexion {provider.value} n'est pas configuree sur ce serveur.",
        )

    nonce = secrets.token_urlsafe(24)
    state = create_oauth_state({"provider": provider.value, "nonce": nonce})

    redirect = RedirectResponse(
        url=oauth.build_authorize_url(
            provider, redirect_uri=_redirect_uri(provider), state=state
        ),
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
    redirect.set_cookie(
        OAUTH_STATE_COOKIE_NAME,
        state,
        max_age=OAUTH_STATE_MAX_AGE_SECONDS,
        **cookie_params(),
    )
    return redirect


@router.get("/{provider}/callback", response_class=RedirectResponse)
async def callback(
    provider: AuthProvider,
    session: SessionDep,
    state: Annotated[str, Query()],
    code: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
    noor_oauth_state: Annotated[str | None, Cookie(alias=OAUTH_STATE_COOKIE_NAME)] = None,
) -> RedirectResponse:
    """Retour du fournisseur : verifie l'etat, ouvre la session, renvoie au frontend."""
    if error or not code:
        return _back_to_frontend("acces_refuse")

    # L'etat doit correspondre exactement au cookie pose au depart.
    if not noor_oauth_state or not secrets.compare_digest(state, noor_oauth_state):
        return _back_to_frontend("etat_invalide")

    payload = read_oauth_state(state)
    if payload is None or payload.get("provider") != provider.value:
        return _back_to_frontend("etat_invalide")

    try:
        access_token = await oauth.exchange_code(
            provider, code=code, redirect_uri=_redirect_uri(provider)
        )
        profile = await oauth.fetch_profile(provider, access_token)
    except oauth.OAuthError:
        return _back_to_frontend("echec_fournisseur")

    user = await resolve_or_create_user(
        session,
        provider=profile.provider,
        provider_account_id=profile.account_id,
        email=profile.email,
        display_name=profile.display_name,
        avatar_url=profile.avatar_url,
    )
    await session.commit()

    redirect = _back_to_frontend(None)
    redirect.set_cookie(
        SESSION_COOKIE_NAME,
        create_session_token(user.id),
        max_age=SESSION_MAX_AGE_SECONDS,
        **cookie_params(),
    )
    redirect.delete_cookie(OAUTH_STATE_COOKIE_NAME, path="/")
    return redirect


def _back_to_frontend(error_code: str | None) -> RedirectResponse:
    destination = (
        f"{settings.frontend_url}/connexion?erreur={error_code}"
        if error_code
        else f"{settings.frontend_url}/tableau-de-bord"
    )
    return RedirectResponse(url=destination, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/me", response_model=UserPublic)
async def me(user: CurrentUser) -> UserPublic:
    return UserPublic.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")


@router.get("/providers")
async def providers() -> dict[str, list[str]]:
    """Fournisseurs reellement utilisables, pour que le frontend n'affiche pas un bouton mort."""
    return {
        "available": [
            name.value for name, config in oauth.PROVIDERS.items() if config.is_configured
        ]
    }
