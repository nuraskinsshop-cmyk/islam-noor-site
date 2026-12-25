"""Consultation et telechargement des fichiers d'un projet.

Les fichiers ne sont jamais servis depuis un chemin fourni par le client :
on passe par l'identifiant d'un enregistrement, dont on verifie le
proprietaire. C'est ce qui empeche de lire le projet d'un autre en devinant
une URL.
"""

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.models.enums import MediaKind
from app.models.media import MediaAsset
from app.services import media as media_service
from app.services import projects as projects_service
from app.services.storage import StorageError, get_storage

router = APIRouter(prefix="/projects/{project_id}/media", tags=["media"])


class MediaPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: MediaKind
    mime_type: str
    bytes_size: int
    duration_seconds: float | None
    producer: str


async def _owned_asset(
    session: SessionDep, project_id: uuid.UUID, asset_id: uuid.UUID, user: CurrentUser
) -> MediaAsset:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")

    result = await session.execute(
        select(MediaAsset).where(
            MediaAsset.id == asset_id, MediaAsset.project_id == project_id
        )
    )
    asset = result.scalar_one_or_none()
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fichier introuvable.")
    return asset


@router.get("", response_model=list[MediaPublic])
async def listing(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> list[MediaPublic]:
    project = await projects_service.get_project(
        session, project_id=project_id, owner_id=user.id
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projet introuvable.")

    result = await session.execute(
        select(MediaAsset)
        .where(MediaAsset.project_id == project_id)
        .order_by(MediaAsset.kind, MediaAsset.created_at)
    )
    return [MediaPublic.model_validate(asset) for asset in result.scalars().all()]


@router.get("/{asset_id}/fichier")
async def download(
    project_id: uuid.UUID, asset_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """Sert le fichier, d'où qu'il vienne.

    Le propriétaire est vérifié ici, avant toute chose. Quand la pièce est
    archivée, on renvoie vers un lien signé de courte durée plutôt que de
    faire transiter la vidéo par l'API : c'est le travail du stockage.
    """
    asset = await _owned_asset(session, project_id, asset_id, user)

    if asset.remote_key:
        try:
            url = await get_storage().signed_url(asset.remote_key)
        except StorageError as error:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Le stockage des médias est injoignable.",
            ) from error
        if url:
            return RedirectResponse(url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    path = media_service.absolute_path(asset.path)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=(
                "Le fichier a été produit mais n'est plus disponible. "
                "Relancez la production."
            ),
        )
    return FileResponse(path, media_type=asset.mime_type, filename=path.name)
