"""Modeles SQLAlchemy.

Importer les modeles ici garantit qu'Alembic et `Base.metadata` les voient
tous, quel que soit le point d'entree.
"""

from app.models.enums import (
    AuthProvider,
    ProjectStatus,
    SocialPlatform,
    UserRole,
    VideoFormat,
)
from app.models.project import Project
from app.models.social_account import SocialAccount
from app.models.user import OAuthIdentity, User

__all__ = [
    "AuthProvider",
    "OAuthIdentity",
    "Project",
    "ProjectStatus",
    "SocialAccount",
    "SocialPlatform",
    "User",
    "UserRole",
    "VideoFormat",
]
