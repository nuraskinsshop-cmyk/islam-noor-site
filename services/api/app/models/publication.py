"""Publication d'une video sur un reseau social.

Trois exigences dictent cette table :

- **Idempotence.** Un envoi ne doit jamais partir deux fois parce qu'une
  reponse s'est perdue. Une cle unique par (projet, plateforme, fichier)
  rend le second envoi inoffensif.
- **Tracabilite.** Chaque tentative est journalisee, avec le code et le
  message renvoyes. Un echec se diagnostique sans relire les journaux du
  serveur.
- **Validation humaine.** Rien ne part tant que le projet n'a pas ete
  valide ; la contrainte est verifiee dans le service, pas dans l'interface.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import PublicationStatus, SocialPlatform

if TYPE_CHECKING:
    from app.models.project import Project


class Publication(Base):
    """Une video envoyee, ou a envoyer, sur une plateforme."""

    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_publication_idempotency"),
        Index("ix_publications_project", "project_id", "platform"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[SocialPlatform] = mapped_column(
        Enum(SocialPlatform, name="social_platform"), nullable=False
    )

    # Derivee du projet, de la plateforme et du fichier : rejouer le meme
    # envoi retombe sur la meme ligne au lieu de publier une seconde fois.
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)

    status: Mapped[PublicationStatus] = mapped_column(
        Enum(PublicationStatus, name="publication_status"),
        default=PublicationStatus.EN_ATTENTE,
        nullable=False,
    )
    # Identifiant rendu par la plateforme : la preuve que l'envoi a abouti.
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    external_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    caption: Mapped[str] = mapped_column(Text, nullable=False, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    project: Mapped["Project"] = relationship(back_populates="publications")
    tries: Mapped[list["PublicationAttempt"]] = relationship(
        back_populates="publication",
        cascade="all, delete-orphan",
        order_by="PublicationAttempt.at",
        lazy="selectin",
    )

    @property
    def is_sent(self) -> bool:
        return self.status in {PublicationStatus.ENVOYEE, PublicationStatus.PUBLIEE}


class PublicationAttempt(Base):
    """Une tentative d'envoi, reussie ou non."""

    __tablename__ = "publication_attempts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    publication_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publications.id", ondelete="CASCADE"), nullable=False
    )

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    succeeded: Mapped[bool] = mapped_column(default=False, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    publication: Mapped["Publication"] = relationship(back_populates="tries")
