"""Fichiers produits par un projet : voix, sous-titres, visuels, video finale.

La table garde le chemin et les mesures, pas les octets. Un fichier disparu
du disque se voit donc immediatement, plutot que de se deviner a l'execution.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import MediaKind

if TYPE_CHECKING:
    from app.models.project import Project


class MediaAsset(Base):
    """Un fichier appartenant a un projet."""

    __tablename__ = "media_assets"
    __table_args__ = (Index("ix_media_assets_project_kind", "project_id", "kind"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )

    kind: Mapped[MediaKind] = mapped_column(Enum(MediaKind, name="media_kind"), nullable=False)
    # Chemin relatif au dossier de stockage : deplacer le stockage ne casse rien.
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    bytes_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Cle dans le stockage objet, quand la piece y a ete archivee. Nulle
    # tant que le fichier ne vit que sur le disque de travail.
    remote_key: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Qui l'a produit, avec quels reglages : indispensable pour refaire a l'identique.
    producer: Mapped[str] = mapped_column(String(80), nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    project: Mapped["Project"] = relationship(back_populates="media")
