"""File de production : un travail de rendu et ses etapes.

Un rendu dure des minutes, une requete HTTP dure des secondes : le travail est
donc un objet persistant, repris la ou il s'est arrete. Chaque etape garde son
resultat, si bien qu'une reprise ne refait pas ce qui a reussi.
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
from app.models.enums import JobStage, JobStatus

if TYPE_CHECKING:
    from app.models.project import Project


class RenderJob(Base):
    """Une execution complete de la chaine de production, pour un projet."""

    __tablename__ = "render_jobs"
    __table_args__ = (
        Index("ix_render_jobs_project_created", "project_id", "created_at"),
        Index("ix_render_jobs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )

    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), default=JobStatus.EN_ATTENTE, nullable=False
    )
    # Etape en cours ou derniere etape atteinte : ce que l'interface affiche.
    current_stage: Mapped[JobStage | None] = mapped_column(
        Enum(JobStage, name="job_stage"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Numero de tentative : une reprise incremente, elle ne cree pas un doublon.
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="jobs")
    steps: Mapped[list["JobStep"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobStep.position",
        lazy="selectin",
    )

    @property
    def progress(self) -> float:
        """Part des etapes terminees, entre 0 et 1."""
        if not self.steps:
            return 0.0
        done = sum(1 for step in self.steps if step.status is JobStatus.TERMINE)
        return round(done / len(self.steps), 3)

    @property
    def is_finished(self) -> bool:
        return self.status in {JobStatus.TERMINE, JobStatus.ECHEC, JobStatus.ANNULE}


class JobStep(Base):
    """Une etape d'un travail. Son resultat survit a une reprise."""

    __tablename__ = "job_steps"
    __table_args__ = (
        UniqueConstraint("job_id", "stage", name="uq_job_step_stage"),
        Index("ix_job_steps_job_position", "job_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("render_jobs.id", ondelete="CASCADE"), nullable=False
    )

    stage: Mapped[JobStage] = mapped_column(Enum(JobStage, name="job_stage"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), default=JobStatus.EN_ATTENTE, nullable=False
    )

    # Ce que l'etape a produit : chemins, identifiants, mesures. Relu a la reprise.
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Message court destine a l'utilisateur, pas au journal technique.
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped["RenderJob"] = relationship(back_populates="steps")

    @property
    def duration_seconds(self) -> float | None:
        if self.started_at is None or self.finished_at is None:
            return None
        return round((self.finished_at - self.started_at).total_seconds(), 2)
