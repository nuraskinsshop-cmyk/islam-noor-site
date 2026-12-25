import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import SourceGrade, SourceKind
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.script import Scene


class Source(UUIDMixin, TimestampMixin, Base):
    """Une citation verifiee : verset ou hadith.

    C'est la table qui tient la promesse du produit. Aucune ligne n'est ecrite
    par un modele de langage : le corpus est importe depuis un jeu de donnees
    publie, et le LLM ne peut que choisir une reference existante.
    """

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("kind", "reference", name="uq_source_kind_reference"),
        Index("ix_sources_themes", "themes", postgresql_using="gin"),
        Index("ix_sources_search_fr", "search_fr", postgresql_using="gin"),
    )

    kind: Mapped[SourceKind] = mapped_column(
        Enum(SourceKind, name="source_kind", native_enum=False), nullable=False, index=True
    )
    # Reference canonique et lisible : "2:155" pour un verset, "bukhari:6465" pour un hadith.
    reference: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    collection: Mapped[str] = mapped_column(String(120), nullable=False)
    chapter_number: Mapped[int | None] = mapped_column(Integer, index=True)
    verse_number: Mapped[int | None] = mapped_column(Integer)
    chapter_name: Mapped[str | None] = mapped_column(String(160))

    text_arabic: Mapped[str | None] = mapped_column(Text)
    # Traductions par code langue : {"fr": "...", "en": "..."}.
    translations: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, nullable=False)

    grade: Mapped[SourceGrade] = mapped_column(
        Enum(SourceGrade, name="source_grade", native_enum=False),
        default=SourceGrade.MUTAWATIR,
        nullable=False,
    )
    # Qui a etabli ce texte : indispensable pour afficher l'attribution.
    attribution: Mapped[str | None] = mapped_column(String(200))
    themes: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)

    # Index de recherche plein texte francais, calcule a l'import.
    # Une colonne dediee plutot qu'un index fonctionnel : le contenu indexe
    # reste visible et verifiable.
    search_fr: Mapped[str | None] = mapped_column(TSVECTOR)

    scenes: Mapped[list["Scene"]] = relationship(
        secondary="scene_sources", back_populates="sources", viewonly=True
    )

    @property
    def label(self) -> str:
        """Libelle affichable a l'ecran, par exemple « Coran 2:155 (Al-Baqarah) »."""
        base = f"{self.collection} {self.reference}"
        return f"{base} ({self.chapter_name})" if self.chapter_name else base

    def text_in(self, language: str) -> str | None:
        return self.translations.get(language)


class SceneSource(UUIDMixin, TimestampMixin, Base):
    """Rattachement verifie entre une scene et une source.

    L'existence de cette ligne est la preuve qu'une citation affichee provient
    du corpus. Le controle de conformite rejette toute citation sans rattachement.
    """

    __tablename__ = "scene_sources"
    __table_args__ = (UniqueConstraint("scene_id", "source_id", name="uq_scene_source"),)

    scene_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("scenes.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sources.id", ondelete="RESTRICT"), index=True
    )
    # Langue effectivement affichee pour cette citation.
    language: Mapped[str] = mapped_column(String(5), default="fr", nullable=False)
