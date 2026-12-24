import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ProjectStatus, VideoFormat

IDEA_MIN = 10
IDEA_MAX = 2000


class ProjectCreate(BaseModel):
    """Creation d'un projet. Seule l'idee est vraiment requise.

    Le titre est facultatif : s'il manque, il est derive de l'idee.
    """

    idea: str = Field(min_length=IDEA_MIN, max_length=IDEA_MAX)
    title: str | None = Field(default=None, max_length=200)
    video_format: VideoFormat = VideoFormat.VERTICAL_9_16
    target_duration_seconds: int = Field(default=45, ge=10, le=180)
    language: str = Field(default="fr", pattern="^(fr|ar|en)$")
    tone: str | None = Field(default=None, max_length=80)
    requires_human_review: bool = True


class ProjectUpdate(BaseModel):
    """Mise a jour partielle : seuls les champs fournis sont modifies."""

    idea: str | None = Field(default=None, min_length=IDEA_MIN, max_length=IDEA_MAX)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: ProjectStatus | None = None
    video_format: VideoFormat | None = None
    target_duration_seconds: int | None = Field(default=None, ge=10, le=180)
    language: str | None = Field(default=None, pattern="^(fr|ar|en)$")
    tone: str | None = Field(default=None, max_length=80)
    requires_human_review: bool | None = None


class ProjectPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    idea: str
    status: ProjectStatus
    video_format: VideoFormat
    target_duration_seconds: int
    language: str
    tone: str | None
    requires_human_review: bool
    created_at: datetime
    updated_at: datetime


class ProjectPage(BaseModel):
    """Page de resultats : le total evite au client de deviner s'il reste des pages."""

    items: list[ProjectPublic]
    total: int
    limit: int
    offset: int
