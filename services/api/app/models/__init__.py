"""Modeles SQLAlchemy.

Importer les modeles ici garantit qu'Alembic et `Base.metadata` les voient
tous, quel que soit le point d'entree.
"""

from app.models.enums import (
    AuthProvider,
    JobStage,
    JobStatus,
    MediaKind,
    ProjectStatus,
    PublicationStatus,
    SceneRole,
    SocialPlatform,
    SourceGrade,
    SourceKind,
    UserRole,
    VideoFormat,
)
from app.models.job import JobStep, RenderJob
from app.models.media import MediaAsset
from app.models.project import Project
from app.models.publication import Publication, PublicationAttempt
from app.models.script import Scene, Script
from app.models.social_account import SocialAccount
from app.models.source import SceneSource, Source
from app.models.user import OAuthIdentity, User

__all__ = [
    "AuthProvider",
    "JobStage",
    "JobStatus",
    "MediaKind",
    "OAuthIdentity",
    "JobStep",
    "MediaAsset",
    "Project",
    "Publication",
    "PublicationAttempt",
    "RenderJob",
    "ProjectStatus",
    "PublicationStatus",
    "Scene",
    "SceneRole",
    "SceneSource",
    "Script",
    "SocialAccount",
    "SocialPlatform",
    "Source",
    "SourceGrade",
    "SourceKind",
    "User",
    "UserRole",
    "VideoFormat",
]
