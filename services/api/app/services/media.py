"""Outils fichiers et FFmpeg.

FFmpeg est pilote directement, en ligne de commande, et non via une
bibliotheque Python qui chargerait les images en memoire : une video verticale
de 60 secondes represente des milliers d'images, le flux doit rester sur le
disque.
"""

import asyncio
import json
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.config import get_settings
from app.models.enums import MediaKind

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models.media import MediaAsset

logger = logging.getLogger(__name__)
settings = get_settings()

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


class MediaError(Exception):
    """Une commande FFmpeg a echoue, ou l'outil est absent."""


@dataclass(slots=True)
class CommandResult:
    code: int
    stdout: str
    stderr: str


def storage_root() -> Path:
    root = Path(settings.storage_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def project_dir(project_id: uuid.UUID, *parts: str) -> Path:
    """Dossier de travail d'un projet. Cree les niveaux manquants."""
    path = storage_root() / "projects" / str(project_id)
    for part in parts:
        path = path / part
    path.mkdir(parents=True, exist_ok=True)
    return path


def relative_path(path: Path) -> str:
    """Chemin enregistre en base : relatif a la racine de stockage."""
    return str(path.resolve().relative_to(storage_root()))


def absolute_path(relative: str) -> Path:
    return storage_root() / relative


async def run(*args: str, timeout: float = 600) -> CommandResult:  # noqa: ASYNC109
    """Execute une commande externe sans bloquer la boucle asyncio.

    Le delai est un parametre, et non un `asyncio.timeout` cote appelant :
    annuler l'attente laisserait FFmpeg tourner en fond. Ici le processus est
    reellement tue.
    """
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError as error:
        process.kill()
        raise MediaError(f"La commande {args[0]} a depasse {timeout:.0f} s.") from error
    return CommandResult(
        process.returncode or 0,
        out.decode(errors="replace"),
        err.decode(errors="replace"),
    )


async def ffmpeg(*args: str, timeout: float = 900) -> None:  # noqa: ASYNC109
    """Lance FFmpeg. Leve une erreur lisible plutot qu'un code de retour muet."""
    result = await run(FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args, timeout=timeout)
    if result.code != 0:
        tail = result.stderr.strip().splitlines()[-3:]
        raise MediaError("FFmpeg a echoue : " + " / ".join(tail or ["raison inconnue"]))


async def probe_duration(path: Path) -> float:
    """Duree reelle d'un media, mesuree et non estimee."""
    result = await run(
        FFPROBE,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
        timeout=60,
    )
    if result.code != 0:
        raise MediaError(f"Impossible de mesurer {path.name}.")
    try:
        return round(float(json.loads(result.stdout)["format"]["duration"]), 3)
    except (KeyError, ValueError, json.JSONDecodeError) as error:
        raise MediaError(f"Duree illisible pour {path.name}.") from error


async def concat_audio(parts: list[Path], destination: Path) -> float:
    """Colle des pistes audio bout a bout, sans reencoder deux fois."""
    if not parts:
        raise MediaError("Aucune piste a assembler.")

    listing = destination.parent / f"{destination.stem}-parts.txt"
    # Les chemins sont quotes : un apostrophe dans un nom casserait le demuxer.
    listing.write_text(
        "\n".join(f"file '{part.resolve().as_posix()}'" for part in parts) + "\n",
        encoding="utf-8",
    )
    await ffmpeg(
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "128k",
        str(destination),
    )
    listing.unlink(missing_ok=True)
    return await probe_duration(destination)


async def silence(destination: Path, seconds: float) -> None:
    """Piste silencieuse, utilisee quand une voix manque pour une scene."""
    await ffmpeg(
        "-f", "lavfi", "-i", "anullsrc=channel_layout=mono:sample_rate=44100",
        "-t", f"{max(seconds, 0.1):.3f}", "-c:a", "aac", "-b:a", "128k",
        str(destination),
    )


def tool_available(name: str) -> bool:
    return shutil.which(name) is not None


# --- Archivage vers le stockage objet ------------------------------------

# Ce qu'on garde durablement. Les fichiers intermediaires (fonds, pistes
# de travail) restent sur le disque : les refaire coute moins cher que
# les stocker.
DURABLE_KINDS = frozenset({MediaKind.VIDEO, MediaKind.MINIATURE, MediaKind.VOIX,
                           MediaKind.SOUS_TITRES, MediaKind.AUDIO})


def remote_key_for(project_id: uuid.UUID, relative: str) -> str:
    """Cle objet d'une piece : son chemin relatif, tel quel.

    Garder l'arborescence plutot que le seul nom de fichier evite qu'une
    piece en ecrase une autre : `rendu/video.mp4` et `fonds/video.mp4`
    portent le meme nom.
    """
    return str(Path(relative).as_posix())


async def archive(asset: "MediaAsset") -> bool:
    """Televerse une piece durable. Rend vrai si elle est desormais distante.

    Un echec de televersement n'interrompt pas la production : la video
    existe sur le disque, elle est simplement moins durable. On le
    journalise plutot que de perdre un rendu de quarante secondes.
    """
    from app.services.storage import StorageError, get_storage

    storage = get_storage()
    if not storage.is_remote or asset.kind not in DURABLE_KINDS or asset.remote_key:
        return bool(asset.remote_key)

    key = remote_key_for(asset.project_id, asset.path)
    try:
        await storage.upload(absolute_path(asset.path), key, content_type=asset.mime_type)
    except StorageError:
        logger.warning("Archivage de %s impossible ; le fichier reste local.", asset.path,
                       exc_info=True)
        return False
    asset.remote_key = key
    return True


async def archive_all(session: "AsyncSession", project_id: uuid.UUID) -> int:
    """Archive toutes les pieces durables d'un projet pas encore televersees.

    Appele une fois, a la fin du rendu, plutot que dispersee dans chaque
    etape : une etape ajoutee plus tard serait couverte sans rien changer
    ici, et c'est exactement le genre d'oubli qui ne se voit qu'en
    production, quand le conteneur a ete remplace.
    """
    from sqlalchemy import select

    from app.models.media import MediaAsset

    result = await session.execute(
        select(MediaAsset).where(
            MediaAsset.project_id == project_id,
            MediaAsset.kind.in_(DURABLE_KINDS),
            MediaAsset.remote_key.is_(None),
        )
    )
    archivees = 0
    for asset in result.scalars().all():
        if await archive(asset):
            archivees += 1
    if archivees:
        await session.flush()
    return archivees
