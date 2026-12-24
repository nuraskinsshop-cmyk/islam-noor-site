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

from app.core.config import get_settings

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
