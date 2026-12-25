"""Envoi d'une video, idempotent et journalise."""

import hashlib
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MediaKind, ProjectStatus, PublicationStatus, SocialPlatform
from app.models.media import MediaAsset
from app.models.project import Project
from app.models.publication import Publication, PublicationAttempt
from app.models.social_account import SocialAccount
from app.services import media, social
from app.services.publishing.base import Publisher, PublishError
from app.services.publishing.tiktok import TikTokPublisher
from app.services.scripts import load_script

logger = logging.getLogger(__name__)

PUBLISHERS: dict[SocialPlatform, Publisher] = {SocialPlatform.TIKTOK: TikTokPublisher()}
MAX_ATTEMPTS = 3


class PublicationRefused(Exception):
    """L'envoi est refuse avant meme d'atteindre la plateforme."""


def idempotency_key(project_id: uuid.UUID, platform: SocialPlatform, asset_id: uuid.UUID) -> str:
    """Identifie un envoi par ce qu'il envoie, pas par le moment ou il part."""
    raw = f"{project_id}:{platform}:{asset_id}".encode()
    return hashlib.sha256(raw).hexdigest()[:48]


def build_caption(project: Project, references: list[str]) -> str:
    """Legende : le propos, puis les references citees. Jamais l'inverse."""
    lines = [project.title.strip()]
    if references:
        lines.append("")
        lines.append("Sources : " + " · ".join(dict.fromkeys(references)))
    return "\n".join(lines)[:2000]


async def _final_video(session: AsyncSession, project_id: uuid.UUID) -> MediaAsset:
    result = await session.execute(
        select(MediaAsset)
        .where(MediaAsset.project_id == project_id, MediaAsset.kind == MediaKind.VIDEO)
        .order_by(MediaAsset.created_at.desc())
        .limit(1)
    )
    asset = result.scalar_one_or_none()
    if asset is None:
        raise PublicationRefused("Ce projet n'a pas encore de vidéo rendue.")
    if not media.absolute_path(asset.path).exists():
        raise PublicationRefused("La vidéo a disparu du disque. Relancez le rendu.")
    return asset


async def _linked_account(
    session: AsyncSession, *, user_id: uuid.UUID, platform: SocialPlatform
) -> SocialAccount:
    result = await session.execute(
        select(SocialAccount).where(
            SocialAccount.user_id == user_id, SocialAccount.platform == platform
        )
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise PublicationRefused(
            f"Aucun compte {platform} n'est relié. Reliez-le avant de publier."
        )
    return account


async def prepare(
    session: AsyncSession, *, project: Project, platform: SocialPlatform, caption: str | None = None
) -> Publication:
    """Cree ou retrouve l'envoi correspondant a cette video.

    Deux appels pour la meme video rendent la meme ligne : c'est ce qui
    empeche une double publication quand une reponse se perd.
    """
    # Ce qui autorise un envoi, ce n'est pas un etat precis du projet mais
    # deux faits : une video rendue existe, et la relecture humaine, quand
    # elle est requise, a eu lieu. Exiger PRET ici bloquerait la publication
    # lancee dans la meme chaine, ou le projet est encore EN_PRODUCTION.
    if project.status in {ProjectStatus.BROUILLON, ProjectStatus.ECHEC}:
        raise PublicationRefused("Le projet doit être rendu avant d'être publié.")
    validated = {ProjectStatus.PRET, ProjectStatus.PUBLIE}
    if project.requires_human_review and project.status not in validated:
        raise PublicationRefused(
            "Ce projet attend une validation humaine. Validez-le, puis publiez."
        )

    asset = await _final_video(session, project.id)
    key = idempotency_key(project.id, platform, asset.id)

    existing = await session.execute(
        select(Publication).where(Publication.idempotency_key == key)
    )
    found = existing.scalar_one_or_none()
    if found is not None:
        return found

    # Le script est charge explicitement, avec ses scenes et ses sources : y
    # acceder par la relation declencherait une requete hors contexte asyncio.
    script = await load_script(session, project_id=project.id)
    references = [
        source.label for scene in (script.scenes if script else []) for source in scene.sources
    ]
    publication = Publication(
        project_id=project.id,
        platform=platform,
        idempotency_key=key,
        caption=caption or build_caption(project, references),
    )
    session.add(publication)
    try:
        await session.flush()
    except IntegrityError:
        # Course entre deux appels : l'autre a gagne, on reprend sa ligne.
        await session.rollback()
        again = await session.execute(
            select(Publication).where(Publication.idempotency_key == key)
        )
        return again.scalar_one()
    return publication


async def send(
    session: AsyncSession, *, publication: Publication, project: Project, user_id: uuid.UUID
) -> Publication:
    """Envoie, une seule fois. Un envoi deja abouti est rendu tel quel."""
    if publication.is_sent:
        logger.info("Publication %s deja envoyee : rien a refaire.", publication.id)
        return publication

    if publication.attempts >= MAX_ATTEMPTS:
        raise PublicationRefused(
            f"Envoi abandonné après {MAX_ATTEMPTS} tentatives. Dernière erreur : "
            f"{publication.last_error}"
        )

    publisher = PUBLISHERS.get(publication.platform)
    if publisher is None:
        raise PublicationRefused(f"La plateforme {publication.platform} n'est pas gérée.")

    account = await _linked_account(session, user_id=user_id, platform=publication.platform)
    # Le jeton TikTok dure 24 h : on le renouvelle juste avant l'envoi
    # plutot que de decouvrir son expiration au milieu du televersement.
    try:
        token = await social.usable_token(session, account=account)
    except social.LinkError as error:
        raise PublicationRefused(str(error)) from error

    asset = await _final_video(session, project.id)
    publication.attempts += 1
    number = publication.attempts

    try:
        result = await publisher.publish(
            video=media.absolute_path(asset.path),
            caption=publication.caption,
            access_token=token,
        )
    except PublishError as error:
        publication.last_error = str(error)
        publication.status = (
            PublicationStatus.EN_ATTENTE if error.retryable else PublicationStatus.ECHEC
        )
        session.add(
            PublicationAttempt(
                publication_id=publication.id,
                number=number,
                succeeded=False,
                http_status=error.http_status,
                message=str(error),
                detail={"retryable": error.retryable},
            )
        )
        await session.flush()
        # Le journal des tentatives est relu juste apres l'ecriture : sans
        # cela, l'appelant declencherait un chargement paresseux surprise.
        await session.refresh(publication, ["tries"])
        return publication

    publication.status = PublicationStatus.ENVOYEE
    publication.external_id = result.external_id
    publication.external_url = result.external_url
    publication.published_at = datetime.now(UTC)
    publication.last_error = None
    project.status = ProjectStatus.PUBLIE
    session.add(
        PublicationAttempt(
            publication_id=publication.id,
            number=number,
            succeeded=True,
            http_status=result.http_status,
            message="Envoi accepte.",
            detail=result.detail,
        )
    )
    await session.flush()
    await session.refresh(publication, ["tries"])
    return publication
