"""Generation et consultation du script d'un projet."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import CurrentUser, SessionDep, rate_limited
from app.core.ratelimit import ECRITURE
from app.schemas.script import ScriptPublic
from app.services import projects as projects_service
from app.services import scripts as scripts_service
from app.services.planner import PlannerUnavailable, available_planners

router = APIRouter(prefix="/projects/{project_id}/script", tags=["script"])


async def _owned_project(session: SessionDep, project_id: uuid.UUID, user: CurrentUser):  # type: ignore[no-untyped-def]
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")
    return project


@router.post(
    "",
    response_model=ScriptPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limited(ECRITURE, "ecriture"))],
)
async def generate(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ScriptPublic:
    """Genere le script. Relancer remplace le script precedent."""
    project = await _owned_project(session, project_id, user)

    try:
        await scripts_service.generate_script(session, project=project)
    except scripts_service.ScriptBuildError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    except PlannerUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error

    await session.commit()
    script = await scripts_service.load_script(session, project_id=project.id)
    if script is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Le script n'a pas pu etre relu apres generation.",
        )
    return ScriptPublic.model_validate(script)


@router.get("", response_model=ScriptPublic)
async def read(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> ScriptPublic:
    await _owned_project(session, project_id, user)
    script = await scripts_service.load_script(session, project_id=project_id)
    if script is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ce projet n'a pas encore de script.",
        )
    return ScriptPublic.model_validate(script)


@router.get("/planners")
async def planners(_: CurrentUser) -> dict[str, list[str]]:
    """Moteurs de generation reellement utilisables sur ce serveur."""
    return {"available": available_planners()}
