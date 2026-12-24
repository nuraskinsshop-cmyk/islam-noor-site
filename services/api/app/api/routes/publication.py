"""Publication d'un projet sur une plateforme."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, SessionDep, rate_limited
from app.core.ratelimit import PUBLICATION as PUBLICATION_LIMIT
from app.models.enums import PublicationStatus, SocialPlatform
from app.models.publication import Publication
from app.services import autonomy, publishing
from app.services import projects as projects_service
from app.services.scripts import load_script

router = APIRouter(prefix="/projects/{project_id}/publication", tags=["publication"])


class AttemptPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    succeeded: bool
    http_status: int | None
    message: str | None
    at: datetime


class PublicationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    platform: SocialPlatform
    status: PublicationStatus
    external_id: str | None
    external_url: str | None
    caption: str
    attempts: int
    last_error: str | None
    published_at: datetime | None
    tries: list[AttemptPublic]


class ReadinessPublic(BaseModel):
    """Dit si la video peut partir seule, et sinon pourquoi."""

    autonomous_ready: bool
    reasons: list[str]


@router.get("/pret", response_model=ReadinessPublic)
async def readiness(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ReadinessPublic:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")

    script = await load_script(session, project_id=project_id)
    verdict = autonomy.assess(
        script, target_duration_seconds=project.target_duration_seconds
    )
    return ReadinessPublic(autonomous_ready=verdict.passes, reasons=verdict.reasons)


@router.post(
    "",
    response_model=PublicationPublic,
    dependencies=[Depends(rate_limited(PUBLICATION_LIMIT, "publication"))],
)
async def publish(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> PublicationPublic:
    """Envoie la video. Rejouer cet appel ne publie jamais deux fois."""
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")

    try:
        publication = await publishing.prepare(
            session, project=project, platform=SocialPlatform.TIKTOK
        )
        sent = await publishing.send(
            session, publication=publication, project=project, user_id=user.id
        )
    except publishing.PublicationRefused as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    await session.commit()
    await session.refresh(sent, ["tries"])
    return PublicationPublic.model_validate(sent)


@router.get("", response_model=PublicationPublic)
async def read(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> PublicationPublic:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")

    result = await session.execute(
        select(Publication)
        .where(Publication.project_id == project_id)
        .order_by(Publication.created_at.desc())
        .limit(1)
        .options(selectinload(Publication.tries))
    )
    publication = result.scalar_one_or_none()
    if publication is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ce projet n'a pas été publié."
        )
    return PublicationPublic.model_validate(publication)
