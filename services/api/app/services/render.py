"""Rendu video, pilote directement par FFmpeg.

La video est fabriquee en deux passes :

1. un fond par scene, genere (degrade anime) et concatene ;
2. une passe finale qui ajoute la voix et incruste le texte via libass.

FFmpeg est appele en ligne de commande plutot que par une bibliotheque
Python : une verticale de 60 s represente des milliers d'images, qui ne
doivent jamais passer par la memoire du processus.
"""

import json
import logging
from pathlib import Path
from typing import Any

from app.services.media import FFPROBE, MediaError, ffmpeg, probe_duration, run

logger = logging.getLogger(__name__)

FPS = 30
CRF = "21"  # Qualite visuelle elevee, poids raisonnable pour un reseau social.
PRESET = "veryfast"


def _gradient_source(background: dict[str, Any], width: int, height: int, duration: float) -> str:
    """Filtre lavfi d'un fond genere."""
    start = background.get("color_start", "0d1f1b")
    end = background.get("color_end", "1d4b3f")
    speed = float(background.get("speed", 0.05))
    return (
        f"gradients=s={width}x{height}:c0=0x{start}:c1=0x{end}"
        f":x0={width // 4}:y0=0:x1={width - width // 4}:y1={height}"
        f":speed={speed}:d={duration:.3f}:r={FPS}"
    )


async def render_backgrounds(
    scenes: list[dict[str, Any]], *, folder: Path, width: int, height: int
) -> list[Path]:
    """Un segment video muet par scene."""
    produced: list[Path] = []
    for scene in scenes:
        destination = folder / f"fond-{scene['position']:02d}.mp4"
        duration = max(float(scene["duration"]), 0.2)
        await ffmpeg(
            "-f", "lavfi",
            "-i", _gradient_source(scene["background"], width, height, duration),
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", PRESET, "-crf", CRF,
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            str(destination),
            timeout=300,
        )
        produced.append(destination)
    return produced


async def concat_video(parts: list[Path], destination: Path) -> None:
    """Colle les segments bout a bout, sans reencoder."""
    if not parts:
        raise MediaError("Aucun segment a assembler.")
    listing = destination.parent / f"{destination.stem}-parts.txt"
    listing.write_text(
        "\n".join(f"file '{part.resolve().as_posix()}'" for part in parts) + "\n",
        encoding="utf-8",
    )
    await ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(destination))
    listing.unlink(missing_ok=True)


def _escape_filter_path(path: Path) -> str:
    """Un chemin dans un filtre FFmpeg : les deux-points separent les options."""
    return str(path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


async def burn(
    *,
    video: Path,
    audio: Path,
    ass_file: Path,
    destination: Path,
    fonts_dir: Path | None = None,
) -> float:
    """Passe finale : voix, texte incruste, et duree calee sur la plus courte piste."""
    subtitles = f"ass=filename='{_escape_filter_path(ass_file)}'"
    if fonts_dir is not None:
        subtitles += f":fontsdir='{_escape_filter_path(fonts_dir)}'"

    await ffmpeg(
        "-i", str(video),
        "-i", str(audio),
        "-filter_complex", f"[0:v]{subtitles}[v]",
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        # La video s'arrete avec la voix : pas de silence final.
        "-shortest",
        "-movflags", "+faststart",
        str(destination),
        timeout=1800,
    )
    return await probe_duration(destination)


async def thumbnail(video: Path, destination: Path, *, at: float = 1.0) -> None:
    """Vignette prise sur une image reelle de la video."""
    await ffmpeg(
        "-ss", f"{max(at, 0):.3f}", "-i", str(video),
        "-frames:v", "1", "-q:v", "3",
        str(destination),
        timeout=120,
    )


async def inspect(path: Path) -> dict[str, Any]:
    """Mesure le fichier produit, pour le verifier plutot que le supposer."""
    result = await run(
        FFPROBE, "-v", "error",
        "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate,channels",
        "-show_entries", "format=duration,size,bit_rate",
        "-of", "json", str(path),
        timeout=60,
    )
    if result.code != 0:
        raise MediaError(f"Impossible d'inspecter {path.name}.")

    data = json.loads(result.stdout)
    streams: list[dict[str, Any]] = data.get("streams", [])
    empty: dict[str, Any] = {}
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), empty)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), empty)
    return {
        "width": video_stream.get("width"),
        "height": video_stream.get("height"),
        "video_codec": video_stream.get("codec_name"),
        "audio_codec": audio_stream.get("codec_name"),
        "duration": round(float(data.get("format", {}).get("duration", 0)), 3),
        "bytes": int(data.get("format", {}).get("size", 0)),
    }
