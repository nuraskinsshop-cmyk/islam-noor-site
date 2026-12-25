"""Consultation du corpus de sources verifiees.

Le corpus est en lecture seule depuis l'API : il s'alimente par import
(`python -m app.cli import-quran`), jamais par ecriture utilisateur.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, SessionDep
from app.models.enums import SourceGrade, SourceKind
from app.schemas.source import SourcePage, SourcePublic
from app.services import corpus
from app.services.themes import known_themes

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("/themes")
async def list_themes() -> dict[str, list[str]]:
    """Themes disponibles pour filtrer. Liste fixe et auditable."""
    return {"themes": known_themes()}


@router.get("", response_model=SourcePage)
async def search(
    _: CurrentUser,
    session: SessionDep,
    query: Annotated[str | None, Query(alias="q", max_length=200)] = None,
    kind: Annotated[SourceKind | None, Query(alias="nature")] = None,
    theme: Annotated[str | None, Query(alias="theme", max_length=40)] = None,
    grade: Annotated[SourceGrade | None, Query(alias="degre")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SourcePage:
    items, total = await corpus.search_sources(
        session, query=query, kind=kind, theme=theme, grade=grade, limit=limit, offset=offset
    )
    return SourcePage(
        items=[SourcePublic.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{source_id}", response_model=SourcePublic)
async def read(source_id: uuid.UUID, _: CurrentUser, session: SessionDep) -> SourcePublic:
    source = await corpus.get_source(session, source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source introuvable.")
    return SourcePublic.model_validate(source)
