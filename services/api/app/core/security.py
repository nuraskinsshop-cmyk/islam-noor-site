"""Signature de session et chiffrement des jetons de plateforme.

Deux secrets distincts, deux usages distincts :
- `session_secret` signe le cookie de session (integrite, pas confidentialite) ;
- `token_encryption_key` chiffre les jetons OAuth des plateformes au repos.
"""

import uuid
from typing import Any, Final

from cryptography.fernet import Fernet, InvalidToken
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import get_settings

settings = get_settings()

SESSION_COOKIE_NAME: Final = "noor_session"
SESSION_MAX_AGE_SECONDS: Final = 60 * 60 * 24 * 14  # 14 jours

OAUTH_STATE_COOKIE_NAME: Final = "noor_oauth_state"
OAUTH_STATE_MAX_AGE_SECONDS: Final = 60 * 10  # 10 minutes

_session_serializer = URLSafeTimedSerializer(settings.session_secret, salt="session")
_state_serializer = URLSafeTimedSerializer(settings.session_secret, salt="oauth-state")
_fernet = Fernet(settings.token_encryption_key.encode())


def cookie_params() -> dict[str, Any]:
    """Attributs communs aux cookies poses par l'API.

    `secure` n'est actif qu'en production : en local l'API est servie en HTTP.
    """
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": settings.is_production,
        "path": "/",
    }


def create_session_token(user_id: uuid.UUID) -> str:
    return _session_serializer.dumps(str(user_id))


def read_session_token(token: str) -> uuid.UUID | None:
    """Renvoie l'identifiant signe, ou None si la signature est invalide ou expiree."""
    try:
        raw = _session_serializer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        return None


def create_oauth_state(payload: dict[str, Any]) -> str:
    """Etat OAuth signe, pose en cookie pour verifier le retour du fournisseur (anti-CSRF)."""
    return _state_serializer.dumps(payload)


def read_oauth_state(token: str) -> dict[str, Any] | None:
    try:
        raw = _state_serializer.loads(token, max_age=OAUTH_STATE_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    return raw if isinstance(raw, dict) else None


def encrypt_token(plaintext: str) -> str:
    return _fernet.encrypt(plaintext.encode()).decode()


def decrypt_token(ciphertext: str) -> str | None:
    """Renvoie None plutot que de lever : un jeton illisible est un jeton a renouveler."""
    try:
        return _fernet.decrypt(ciphertext.encode()).decode()
    except InvalidToken:
        return None
