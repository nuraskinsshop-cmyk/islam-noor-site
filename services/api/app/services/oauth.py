"""Connexion OAuth 2.0 avec Google et GitHub.

Le flux est volontairement explicite plutot que delegue a une integration
framework : l'etat anti-CSRF voyage dans un cookie signe (app.core.security),
l'API reste sans etat serveur.
"""

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import get_settings
from app.models.enums import AuthProvider

settings = get_settings()


class OAuthError(Exception):
    """Echec d'un echange avec le fournisseur d'identite."""


@dataclass(frozen=True, slots=True)
class OAuthProfile:
    """Identite normalisee, independante du fournisseur."""

    provider: AuthProvider
    account_id: str
    email: str
    display_name: str
    avatar_url: str | None


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    client_id: str
    client_secret: str
    authorize_url: str
    token_url: str
    scope: str

    @property
    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)


PROVIDERS: dict[AuthProvider, ProviderConfig] = {
    AuthProvider.GOOGLE: ProviderConfig(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",  # noqa: S106 (URL, pas un secret)
        scope="openid email profile",
    ),
    AuthProvider.GITHUB: ProviderConfig(
        client_id=settings.github_client_id,
        client_secret=settings.github_client_secret,
        authorize_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",  # noqa: S106 (URL)
        scope="read:user user:email",
    ),
}


def build_authorize_url(provider: AuthProvider, *, redirect_uri: str, state: str) -> str:
    config = PROVIDERS[provider]
    params = {
        "client_id": config.client_id,
        "redirect_uri": redirect_uri,
        "scope": config.scope,
        "state": state,
        "response_type": "code",
    }
    request = httpx.Request("GET", config.authorize_url, params=params)
    return str(request.url)


async def exchange_code(
    provider: AuthProvider, *, code: str, redirect_uri: str
) -> str:
    """Echange le code d'autorisation contre un jeton d'acces."""
    config = PROVIDERS[provider]
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            config.token_url,
            data={
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            headers={"Accept": "application/json"},
        )

    if response.status_code != httpx.codes.OK:
        raise OAuthError(f"{provider} a refuse l'echange du code.")

    payload: dict[str, Any] = response.json()
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise OAuthError(f"{provider} n'a pas renvoye de jeton d'acces.")
    return access_token


async def fetch_profile(provider: AuthProvider, access_token: str) -> OAuthProfile:
    if provider is AuthProvider.GOOGLE:
        return await _fetch_google_profile(access_token)
    return await _fetch_github_profile(access_token)


async def _fetch_google_profile(access_token: str) -> OAuthProfile:
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    if response.status_code != httpx.codes.OK:
        raise OAuthError("Profil Google illisible.")

    data: dict[str, Any] = response.json()
    email = data.get("email")
    account_id = data.get("sub")
    if not email or not account_id:
        raise OAuthError("Google n'a pas fourni d'adresse verifiee.")

    return OAuthProfile(
        provider=AuthProvider.GOOGLE,
        account_id=str(account_id),
        email=str(email),
        display_name=str(data.get("name") or email),
        avatar_url=data.get("picture"),
    )


async def _fetch_github_profile(access_token: str) -> OAuthProfile:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        user_response = await client.get("https://api.github.com/user", headers=headers)
        if user_response.status_code != httpx.codes.OK:
            raise OAuthError("Profil GitHub illisible.")
        data: dict[str, Any] = user_response.json()

        email = data.get("email")
        if not email:
            # GitHub masque l'adresse par defaut : il faut la demander a part.
            emails_response = await client.get(
                "https://api.github.com/user/emails", headers=headers
            )
            if emails_response.status_code == httpx.codes.OK:
                email = _pick_github_email(emails_response.json())

    account_id = data.get("id")
    if not email or not account_id:
        raise OAuthError("GitHub n'a pas fourni d'adresse verifiee.")

    return OAuthProfile(
        provider=AuthProvider.GITHUB,
        account_id=str(account_id),
        email=str(email),
        display_name=str(data.get("name") or data.get("login") or email),
        avatar_url=data.get("avatar_url"),
    )


def _pick_github_email(entries: Any) -> str | None:
    """Retient l'adresse principale et verifiee ; a defaut, la premiere verifiee."""
    if not isinstance(entries, list):
        return None

    verified = [
        entry
        for entry in entries
        if isinstance(entry, dict) and entry.get("verified") and entry.get("email")
    ]
    for entry in verified:
        if entry.get("primary"):
            return str(entry["email"])
    return str(verified[0]["email"]) if verified else None
