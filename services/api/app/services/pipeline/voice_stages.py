"""Etapes voix off et sous-titres."""

import logging
from typing import Any

from sqlalchemy import delete, select

from app.models.enums import JobStage, MediaKind
from app.models.media import MediaAsset
from app.services import media
from app.services.pipeline.runner import StageContext, StageFailed, stage
from app.services.scripts import load_script
from app.services.subtitles import Cue, cues_for_scene, to_srt, to_vtt
from app.services.voice import VoiceUnavailable, get_voice

logger = logging.getLogger(__name__)


async def _replace_assets(context: StageContext, kinds: list[MediaKind]) -> None:
    """Efface les fichiers d'un type avant de les refaire : pas d'empilement."""
    result = await context.session.execute(
        select(MediaAsset).where(
            MediaAsset.project_id == context.project.id, MediaAsset.kind.in_(kinds)
        )
    )
    for asset in result.scalars().all():
        media.absolute_path(asset.path).unlink(missing_ok=True)
    await context.session.execute(
        delete(MediaAsset).where(
            MediaAsset.project_id == context.project.id, MediaAsset.kind.in_(kinds)
        )
    )
    await context.session.flush()


@stage(JobStage.VOIX)
async def enregistrer_la_voix(context: StageContext) -> dict[str, Any]:
    """Synthetise une piste par scene, puis la piste complete.

    Le texte arabe n'est jamais lu par la synthese : seule la traduction
    francaise est dite, l'arabe restant affiche a l'ecran.
    """
    script = await load_script(context.session, project_id=context.project.id)
    if script is None or not script.scenes:
        raise StageFailed("Aucun script a mettre en voix.")

    provider = get_voice()
    folder = media.project_dir(context.project.id, "voix")
    await _replace_assets(context, [MediaKind.VOIX, MediaKind.AUDIO])

    parts: list[Any] = []
    timings: list[dict[str, Any]] = []
    cursor = 0.0

    for scene in script.scenes:
        destination = folder / f"scene-{scene.position:02d}.m4a"
        try:
            clip = await provider.synthesize(
                text=scene.narration, language=script.language, destination=destination
            )
        except VoiceUnavailable as error:
            raise StageFailed(f"Voix off indisponible : {error}") from error

        # La duree mesuree remplace l'estimation : tout le montage en depend.
        scene.duration_seconds = clip.duration_seconds
        parts.append(clip.path)
        timings.append(
            {
                "position": scene.position,
                "start": round(cursor, 3),
                "duration": clip.duration_seconds,
            }
        )
        cursor += clip.duration_seconds

        context.session.add(
            MediaAsset(
                project_id=context.project.id,
                kind=MediaKind.VOIX,
                path=media.relative_path(clip.path),
                mime_type="audio/mp4",
                bytes_size=clip.path.stat().st_size,
                duration_seconds=clip.duration_seconds,
                producer=clip.provider,
                meta={"scene": scene.position, "voice": clip.voice},
            )
        )

    full = media.project_dir(context.project.id, "voix") / "piste-complete.m4a"
    try:
        total = await media.concat_audio(parts, full)
    except media.MediaError as error:
        raise StageFailed(f"Assemblage de la voix impossible : {error}") from error

    context.session.add(
        MediaAsset(
            project_id=context.project.id,
            kind=MediaKind.AUDIO,
            path=media.relative_path(full),
            mime_type="audio/mp4",
            bytes_size=full.stat().st_size,
            duration_seconds=total,
            producer=provider.name,
            meta={"scenes": len(parts)},
        )
    )
    await context.session.flush()

    return {
        "provider": provider.name,
        "scenes": len(parts),
        "total_duration": total,
        "timings": timings,
        "audio_path": media.relative_path(full),
        "detail": f"{len(parts)} pistes dites par « {provider.name} », {total:.1f} s au total.",
    }


@stage(JobStage.ALIGNEMENT)
async def aligner_les_sous_titres(context: StageContext) -> dict[str, Any]:
    """Produit les sous-titres sur les durees reellement mesurees."""
    script = await load_script(context.session, project_id=context.project.id)
    if script is None or not script.scenes:
        raise StageFailed("Aucun script a sous-titrer.")

    timings = {
        entry["position"]: entry
        for entry in context.output_of(JobStage.VOIX).get("timings", [])
    }
    if not timings:
        raise StageFailed("Les durees de la voix off manquent : relancez l'etape voix.")

    cues: list[Cue] = []
    for scene in script.scenes:
        timing = timings.get(scene.position)
        if timing is None:
            raise StageFailed(f"La scene {scene.position} n'a pas de piste audio.")
        cues += cues_for_scene(
            scene.narration,
            start=float(timing["start"]),
            duration=float(timing["duration"]),
            first_index=len(cues) + 1,
        )

    if not cues:
        raise StageFailed("Aucun sous-titre n'a pu etre produit.")

    await _replace_assets(context, [MediaKind.SOUS_TITRES])
    folder = media.project_dir(context.project.id, "sous-titres")
    written: list[str] = []

    for name, mime, content in (
        ("sous-titres.srt", "application/x-subrip", to_srt(cues)),
        ("sous-titres.vtt", "text/vtt", to_vtt(cues)),
    ):
        path = folder / name
        path.write_text(content, encoding="utf-8")
        written.append(media.relative_path(path))
        context.session.add(
            MediaAsset(
                project_id=context.project.id,
                kind=MediaKind.SOUS_TITRES,
                path=media.relative_path(path),
                mime_type=mime,
                bytes_size=path.stat().st_size,
                duration_seconds=cues[-1].end,
                producer="noor",
                meta={"cues": len(cues), "format": path.suffix.lstrip(".")},
            )
        )

    await context.session.flush()
    return {
        "cues": len(cues),
        "paths": written,
        "end": cues[-1].end,
        "detail": f"{len(cues)} sous-titres cales sur {cues[-1].end:.1f} s.",
    }
