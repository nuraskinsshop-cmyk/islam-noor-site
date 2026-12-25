"""Lancement et suivi d'un travail de production.

La progression se lit de deux manieres : un GET ponctuel, ou un flux SSE pour
l'interface. Le flux evite au navigateur d'interroger le serveur en boucle.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, SessionDep, rate_limited
from app.core.database import SessionFactory
from app.core.ratelimit import PRODUCTION
from app.models.enums import JobStatus
from app.models.project import Project
from app.schemas.job import JobPublic
from app.services import autonomy, pipeline
from app.services import projects as projects_service
from app.services.queue import QueueUnavailable, enqueue_job

router = APIRouter(prefix="/projects/{project_id}/job", tags=["job"])

# Cadence du flux : assez vif pour paraitre immediat, assez lent pour ne pas
# marteler la base pendant un rendu de plusieurs minutes.
STREAM_INTERVAL_SECONDS = 1.0
STREAM_MAX_SECONDS = 1800


async def _owned(session: SessionDep, project_id: uuid.UUID, user: CurrentUser) -> Project:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")
    return project


@router.post(
    "",
    response_model=JobPublic,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limited(PRODUCTION, "production"))],
)
async def start(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    autonome: Annotated[bool, Query(description="Aller jusqu'a la publication")] = False,
) -> JobPublic:
    """Met un travail en file. Repond tout de suite : le rendu se fait a part.

    En mode autonome la chaine ira jusqu'a la publication, sous reserve du
    seuil de confiance evalue apres l'ecriture du script.
    """
    project = await _owned(session, project_id, user)

    running = await pipeline.latest_job(session, project_id=project.id)
    if running is not None and not running.is_finished:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une production est déjà en cours pour ce projet.",
        )

    # Le credit est decompte avant le depart : le rendu coute, qu'il aboutisse
    # ou non. Une reprise ne le decompte pas une seconde fois.
    try:
        autonomy.consume_quota(user)
    except autonomy.QuotaExhausted as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(error)
        ) from error

    if autonome:
        # Demander la production autonome, c'est accepter que la video parte
        # sans relecture. Le seuil de confiance reste, lui, applique.
        project.requires_human_review = False

    job = await pipeline.create_job(
        session, project=project, with_publication=autonome
    )
    await session.commit()

    try:
        await enqueue_job(job.id)
    except QueueUnavailable as error:
        # Le travail existe en base : il sera repris des que la file revient.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error

    return JobPublic.model_validate(job)


@router.get("", response_model=JobPublic)
async def read(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> JobPublic:
    await _owned(session, project_id, user)
    job = await pipeline.latest_job(session, project_id=project_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Aucune production pour ce projet."
        )
    return JobPublic.model_validate(job)


@router.post("/retry", response_model=JobPublic)
async def retry(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> JobPublic:
    """Relance un travail en echec sans refaire les etapes reussies."""
    await _owned(session, project_id, user)
    job = await pipeline.latest_job(session, project_id=project_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aucune production.")
    if job.status is not JobStatus.ECHEC:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Seule une production en echec peut etre relancee.",
        )

    await pipeline.retry_job(session, job)
    try:
        await enqueue_job(job.id)
    except QueueUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    return JobPublic.model_validate(job)


@router.get("/events")
async def events(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep, request: Request
) -> StreamingResponse:
    """Flux SSE de la progression, jusqu'a la fin du travail."""
    await _owned(session, project_id, user)

    async def stream() -> AsyncIterator[str]:
        elapsed = 0.0
        last = ""
        while elapsed < STREAM_MAX_SECONDS:
            if await request.is_disconnected():
                return

            # Session dediee : le flux vit plus longtemps que la requete.
            async with SessionFactory() as watcher:
                job = await pipeline.latest_job(watcher, project_id=project_id)
                if job is None:
                    yield 'event: absent\ndata: {"detail":"Aucune production."}\n\n'
                    return
                payload = JobPublic.model_validate(job).model_dump_json()
                finished = job.is_finished

            # On n'emet que ce qui a change : le flux reste lisible.
            if payload != last:
                yield f"event: progression\ndata: {payload}\n\n"
                last = payload
            if finished:
                yield "event: fin\ndata: {}\n\n"
                return

            await asyncio.sleep(STREAM_INTERVAL_SECONDS)
            elapsed += STREAM_INTERVAL_SECONDS

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
