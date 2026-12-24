"""Acces aux projets.

Toute lecture et toute ecriture passent par `owner_id` : l'authentification
ne suffit pas, la propriete est verifiee en base (docs/02-architecture.md §2.5).
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ProjectStatus
from app.models.project import Project


async def list_projects(
    session: AsyncSession,
    *,
    owner_id: uuid.UUID,
    status: ProjectStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Project], int]:
    """Renvoie la page demandee et le total, pour que le client pagine sans deviner."""
    filters = [Project.owner_id == owner_id]
    if status is not None:
        filters.append(Project.status == status)

    total = await session.scalar(select(func.count()).select_from(Project).where(*filters))

    result = await session.execute(
        select(Project)
        .where(*filters)
        .order_by(Project.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return result.scalars().all(), int(total or 0)


async def get_project(
    session: AsyncSession, *, project_id: uuid.UUID, owner_id: uuid.UUID
) -> Project | None:
    result = await session.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    return result.scalar_one_or_none()


TITLE_FALLBACK_LENGTH = 70


def derive_title(idea: str) -> str:
    """Titre par defaut : la premiere phrase de l'idee, tronquee proprement."""
    first_sentence = idea.strip().split(".")[0].strip() or idea.strip()
    if len(first_sentence) <= TITLE_FALLBACK_LENGTH:
        return first_sentence
    return first_sentence[: TITLE_FALLBACK_LENGTH - 1].rstrip() + "\u2026"


async def create_project(
    session: AsyncSession, *, owner_id: uuid.UUID, **fields: object
) -> Project:
    """Cree un projet. Le titre se deduit de l'idee s'il n'est pas fourni."""
    if not fields.get("title"):
        idea = fields.get("idea")
        fields["title"] = derive_title(str(idea)) if idea else "Sans titre"
    project = Project(owner_id=owner_id, **fields)
    session.add(project)
    await session.flush()
    return project


async def update_project(session: AsyncSession, project: Project, **fields: object) -> Project:
    for key, value in fields.items():
        setattr(project, key, value)
    await session.flush()
    return project


async def delete_project(session: AsyncSession, project: Project) -> None:
    await session.delete(project)
