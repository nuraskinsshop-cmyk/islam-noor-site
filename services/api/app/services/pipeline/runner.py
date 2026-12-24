"""Execution de la chaine de production, etape par etape.

Deux principes :

1. **Reprise.** Chaque etape enregistre son resultat. Relancer un travail
   reprend a la premiere etape non terminee ; ce qui a reussi n'est pas refait.
2. **Honnetete.** Seules les etapes reellement implementees sont planifiees.
   Une etape absente du registre n'apparait pas dans la progression plutot que
   d'etre affichee comme terminee sans rien faire.
"""

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import JobStage, JobStatus, ProjectStatus
from app.models.job import JobStep, RenderJob
from app.models.project import Project

logger = logging.getLogger(__name__)


class StageFailed(Exception):
    """L'etape a echoue pour une raison exploitable par l'utilisateur."""


@dataclass(slots=True)
class StageContext:
    """Ce dont une etape dispose : la base, le projet, et ce qu'ont produit
    les etapes precedentes."""

    session: AsyncSession
    project: Project
    job: RenderJob
    outputs: dict[JobStage, dict[str, Any]] = field(default_factory=dict)

    def output_of(self, stage: JobStage) -> dict[str, Any]:
        return self.outputs.get(stage, {})


StageHandler = Callable[[StageContext], Awaitable[dict[str, Any]]]

STAGE_HANDLERS: dict[JobStage, StageHandler] = {}


def stage(which: JobStage) -> Callable[[StageHandler], StageHandler]:
    """Enregistre la fonction qui realise une etape."""

    def register(handler: StageHandler) -> StageHandler:
        STAGE_HANDLERS[which] = handler
        return handler

    return register


def planned_stages(*, with_publication: bool = False) -> list[JobStage]:
    """Etapes qu'un travail executera, dans l'ordre de la chaine.

    La publication n'en fait pas partie par defaut : envoyer sur un reseau
    social est un acte explicite, demande par le mode autonome ou par
    l'utilisateur, jamais un effet de bord d'un rendu.
    """
    return [
        item
        for item in JobStage.ordered()
        if item in STAGE_HANDLERS
        and (with_publication or item is not JobStage.PUBLICATION)
    ]


async def create_job(
    session: AsyncSession, *, project: Project, with_publication: bool = False
) -> RenderJob:
    """Cree un travail et ses etapes, toutes en attente."""
    job = RenderJob(project_id=project.id, status=JobStatus.EN_ATTENTE)
    session.add(job)
    await session.flush()

    for position, which in enumerate(
        planned_stages(with_publication=with_publication), start=1
    ):
        session.add(JobStep(job_id=job.id, stage=which, position=position))

    project.status = ProjectStatus.EN_PRODUCTION
    await session.flush()
    await session.refresh(job)
    return job


async def load_job(session: AsyncSession, job_id: uuid.UUID) -> RenderJob | None:
    result = await session.execute(
        select(RenderJob)
        .where(RenderJob.id == job_id)
        .options(selectinload(RenderJob.steps), selectinload(RenderJob.project))
    )
    return result.scalar_one_or_none()


async def latest_job(session: AsyncSession, *, project_id: uuid.UUID) -> RenderJob | None:
    result = await session.execute(
        select(RenderJob)
        .where(RenderJob.project_id == project_id)
        .order_by(RenderJob.created_at.desc())
        .limit(1)
        .options(selectinload(RenderJob.steps))
    )
    return result.scalar_one_or_none()


async def run_job(session: AsyncSession, job: RenderJob) -> RenderJob:
    """Execute le travail, en reprenant apres la derniere etape terminee.

    Chaque etape est committee des qu'elle se termine : si le processus meurt,
    le travail redemarre apres ce qui a deja abouti.
    """
    project = job.project if "project" in job.__dict__ else None
    if project is None:
        project = await session.get(Project, job.project_id)
    if project is None:
        raise StageFailed("Le projet de ce travail n'existe plus.")

    job.status = JobStatus.EN_COURS
    job.error = None
    if job.started_at is None:
        job.started_at = datetime.now(UTC)
    await session.commit()

    context = StageContext(session=session, project=project, job=job)
    # Les etapes deja terminees transmettent leur resultat sans etre rejouees.
    for step in job.steps:
        if step.status is JobStatus.TERMINE:
            context.outputs[step.stage] = step.output

    for step in job.steps:
        if step.status is JobStatus.TERMINE:
            continue

        handler = STAGE_HANDLERS.get(step.stage)
        if handler is None:
            continue

        job.current_stage = step.stage
        step.status = JobStatus.EN_COURS
        step.started_at = datetime.now(UTC)
        step.error = None
        await session.commit()

        try:
            output = await handler(context)
        except StageFailed as error:
            await _fail(session, job, step, project, str(error))
            return job
        except Exception as error:  # noqa: BLE001 - toute panne doit etre visible
            logger.exception("Etape %s du travail %s en echec", step.stage, job.id)
            await _fail(
                session, job, step, project, f"Erreur inattendue a l'etape {step.stage}: {error}"
            )
            return job

        step.output = output
        step.detail = str(output.get("detail") or "") or None
        step.status = JobStatus.TERMINE
        step.finished_at = datetime.now(UTC)
        context.outputs[step.stage] = output
        await session.commit()

    job.status = JobStatus.TERMINE
    job.current_stage = job.steps[-1].stage if job.steps else None
    job.finished_at = datetime.now(UTC)
    # La validation humaine reste la regle : le projet est pret, pas publie.
    project.status = (
        ProjectStatus.A_VALIDER if project.requires_human_review else ProjectStatus.PRET
    )
    await session.commit()
    return job


async def _fail(
    session: AsyncSession, job: RenderJob, step: JobStep, project: Project, message: str
) -> None:
    step.status = JobStatus.ECHEC
    step.error = message
    step.finished_at = datetime.now(UTC)
    job.status = JobStatus.ECHEC
    job.error = message
    job.finished_at = datetime.now(UTC)

    # Un envoi rate ne gache pas la video : elle est rendue et consultable.
    # Marquer le projet « echec » ferait croire le contraire, alors qu'il ne
    # manque qu'une publication que l'utilisateur peut relancer a la main.
    if step.stage is JobStage.PUBLICATION:
        project.status = (
            ProjectStatus.A_VALIDER if project.requires_human_review else ProjectStatus.PRET
        )
    else:
        project.status = ProjectStatus.ECHEC
    await session.commit()


async def retry_job(session: AsyncSession, job: RenderJob) -> RenderJob:
    """Relance un travail en echec : les etapes reussies sont conservees."""
    job.attempt += 1
    job.status = JobStatus.EN_ATTENTE
    job.error = None
    job.finished_at = None
    for step in job.steps:
        if step.status is not JobStatus.TERMINE:
            step.status = JobStatus.EN_ATTENTE
            step.error = None
            step.started_at = None
            step.finished_at = None
    await session.commit()
    return job
