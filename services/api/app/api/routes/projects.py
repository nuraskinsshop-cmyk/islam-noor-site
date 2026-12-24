"""CRUD des projets. Chaque route est cloisonnee par proprietaire."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import CurrentUser, SessionDep, rate_limited
from app.core.ratelimit import ECRITURE
from app.models.enums import ProjectStatus
from app.schemas.project import ProjectCreate, ProjectPage, ProjectPublic, ProjectUpdate
from app.services import projects as projects_service

router = APIRouter(prefix="/projects", tags=["projects"])

@router.get("", response_model=ProjectPage)
async def list_projects(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[ProjectStatus | None, Query(alias="statut")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectPage:
    items, total = await projects_service.list_projects(
        session, owner_id=user.id, status=status_filter, limit=limit, offset=offset
    )
    return ProjectPage(
        items=[ProjectPublic.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ProjectPublic, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limited(ECRITURE, "ecriture"))],
)
async def create_project(
    payload: ProjectCreate, user: CurrentUser, session: SessionDep
) -> ProjectPublic:
    project = await projects_service.create_project(
        session,
        owner_id=user.id,
        idea=payload.idea,
        title=payload.title,
        video_format=payload.video_format,
        target_duration_seconds=payload.target_duration_seconds,
        language=payload.language,
        tone=payload.tone,
        requires_human_review=payload.requires_human_review,
    )
    await session.commit()
    # `created_at` / `updated_at` sont calcules par la base : sans refresh,
    # les lire declencherait une E/S hors contexte asyncio.
    await session.refresh(project)
    return ProjectPublic.model_validate(project)


@router.get("/{project_id}", response_model=ProjectPublic)
async def read_project(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProjectPublic:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")
    return ProjectPublic.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectPublic)
async def update_project(
    project_id: uuid.UUID, payload: ProjectUpdate, user: CurrentUser, session: SessionDep
) -> ProjectPublic:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")

    changes = payload.model_dump(exclude_unset=True)
    if changes:
        await projects_service.update_project(session, project, **changes)
        await session.commit()
        # `updated_at` vient de `onupdate` cote base : il faut le relire.
        await session.refresh(project)
    return ProjectPublic.model_validate(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")
    await projects_service.delete_project(session, project)
    await session.commit()


@router.post("/{project_id}/validation", response_model=ProjectPublic)
async def validate(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProjectPublic:
    """Donne la relecture humaine qu'un projet attend.

    Sans ce geste, un projet marque « a valider » resterait bloque la : c'est
    le seul endroit ou un humain leve la retenue.
    """
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")
    if project.status is not ProjectStatus.A_VALIDER:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Seul un projet en attente de validation peut être validé.",
        )

    project.status = ProjectStatus.PRET
    await session.commit()
    await session.refresh(project)
    return ProjectPublic.model_validate(project)
