import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ProjectStatus, VideoFormat
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.job import RenderJob
    from app.models.media import MediaAsset
    from app.models.publication import Publication
    from app.models.script import Script
    from app.models.user import User


class Project(UUIDMixin, TimestampMixin, Base):
    """Une video en cours de production, depuis l'idee jusqu'a la publication.

    `idea` est la seule entree obligatoire de l'utilisateur : tout le reste
    du pipeline en decoule.
    """

    __tablename__ = "projects"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    idea: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus, name="project_status", native_enum=False),
        default=ProjectStatus.BROUILLON,
        nullable=False,
        index=True,
    )
    video_format: Mapped[VideoFormat] = mapped_column(
        Enum(VideoFormat, name="video_format", native_enum=False),
        default=VideoFormat.VERTICAL_9_16,
        nullable=False,
    )
    target_duration_seconds: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    language: Mapped[str] = mapped_column(String(5), default="fr", nullable=False)
    tone: Mapped[str | None] = mapped_column(String(80))

    # Une revue humaine avant publication reste un etat du workflow,
    # activable par projet (voir docs/01-analyse.md §1.4).
    requires_human_review: Mapped[bool] = mapped_column(default=True, nullable=False)

    owner: Mapped["User"] = relationship(back_populates="projects")
    jobs: Mapped[list["RenderJob"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="RenderJob.created_at"
    )
    media: Mapped[list["MediaAsset"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    publications: Mapped[list["Publication"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    script: Mapped["Script | None"] = relationship(
        back_populates="project", cascade="all, delete-orphan", uselist=False
    )
