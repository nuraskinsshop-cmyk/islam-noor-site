import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import SceneRole
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.source import Source


class Script(UUIDMixin, TimestampMixin, Base):
    """Le script d'un projet : une suite de scenes, plus le verdict de conformite."""

    __tablename__ = "scripts"
    __table_args__ = (UniqueConstraint("project_id", name="uq_script_project"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    # Quel moteur a produit ce script : tracabilite et reproductibilite.
    generator: Mapped[str] = mapped_column(String(80), nullable=False)
    language: Mapped[str] = mapped_column(String(5), default="fr", nullable=False)

    # Verdict du controle de conformite (etape 4 du pipeline).
    is_compliant: Mapped[bool] = mapped_column(default=False, nullable=False)
    compliance_notes: Mapped[str | None] = mapped_column(Text)

    project: Mapped["Project"] = relationship(back_populates="script")
    scenes: Mapped[list["Scene"]] = relationship(
        back_populates="script",
        cascade="all, delete-orphan",
        order_by="Scene.position",
        lazy="selectin",
    )

    @property
    def estimated_duration(self) -> float:
        return round(sum(scene.duration_seconds for scene in self.scenes), 2)


class Scene(UUIDMixin, TimestampMixin, Base):
    """Une scene : un bloc de narration, sa duree, et son intention visuelle."""

    __tablename__ = "scenes"
    __table_args__ = (UniqueConstraint("script_id", "position", name="uq_scene_position"),)

    script_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("scripts.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[SceneRole] = mapped_column(
        Enum(SceneRole, name="scene_role", native_enum=False), nullable=False
    )

    # Le texte dit par la voix off. Pour une scene de citation, il est recopie
    # depuis la source rattachee, jamais redige librement.
    narration: Mapped[str] = mapped_column(Text, nullable=False)
    # Texte affiche a l'ecran s'il differe de la narration (arabe, par exemple).
    on_screen_text: Mapped[str | None] = mapped_column(Text)
    visual_intent: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)

    script: Mapped["Script"] = relationship(back_populates="scenes")
    # Chargement anticipe : une scene est toujours lue avec ses sources, et un
    # chargement paresseux echouerait hors contexte asyncio.
    sources: Mapped[list["Source"]] = relationship(
        secondary="scene_sources", back_populates="scenes", viewonly=True, lazy="selectin"
    )

    @property
    def quotes_a_source(self) -> bool:
        return self.role is SceneRole.CITATION
