"""Etapes visuels, montage et rendu."""

import json
import logging
from typing import Any

from app.models.enums import JobStage, MediaKind, SceneRole
from app.models.media import MediaAsset
from app.services import media, render
from app.services.pipeline.runner import StageContext, StageFailed, stage
from app.services.pipeline.voice_stages import replace_assets
from app.services.scripts import load_script
from app.services.subtitles import Cue, ScreenText, cues_for_scene, to_ass
from app.services.visuals import (
    Timeline,
    TimelineScene,
    VisualRejected,
    background_for,
    check_visual_intent,
)

logger = logging.getLogger(__name__)

TIMELINE_VERSION = 1


@stage(JobStage.VISUELS)
async def choisir_les_visuels(context: StageContext) -> dict[str, Any]:
    """Refuse toute figuration, puis attribue un fond genere a chaque scene."""
    script = await load_script(context.session, project_id=context.project.id)
    if script is None or not script.scenes:
        raise StageFailed("Aucun script a mettre en images.")

    for scene in script.scenes:
        try:
            check_visual_intent(scene.visual_intent)
        except VisualRejected as error:
            raise StageFailed(f"Scène {scene.position} : {error}") from error

    backgrounds = {
        scene.position: background_for(scene.role, scene.position) for scene in script.scenes
    }
    return {
        "backgrounds": backgrounds,
        "checked": len(script.scenes),
        "detail": f"{len(script.scenes)} fonds générés, aucune figuration.",
    }


@stage(JobStage.MONTAGE)
async def construire_la_timeline(context: StageContext) -> dict[str, Any]:
    """Ecrit la timeline JSON : la video entiere, decrite et rejouable."""
    script = await load_script(context.session, project_id=context.project.id)
    if script is None:
        raise StageFailed("Aucun script a monter.")

    voice = context.output_of(JobStage.VOIX)
    align = context.output_of(JobStage.ALIGNEMENT)
    visuals = context.output_of(JobStage.VISUELS)
    if not voice.get("timings"):
        raise StageFailed("Les durees de la voix manquent : relancez l'etape voix.")

    width, height = context.project.video_format.dimensions
    timings = {entry["position"]: entry for entry in voice["timings"]}
    backgrounds = visuals.get("backgrounds", {})

    scenes: list[TimelineScene] = []
    screen_texts: list[ScreenText] = []
    cues: list[Cue] = []

    for scene in script.scenes:
        timing = timings.get(scene.position) or timings.get(str(scene.position))
        if timing is None:
            raise StageFailed(f"La scène {scene.position} n'a pas de piste audio.")

        start = float(timing["start"])
        duration = float(timing["duration"])
        label = scene.sources[0].label if scene.sources else None

        scenes.append(
            TimelineScene(
                position=scene.position,
                role=str(scene.role),
                start=start,
                duration=duration,
                background=backgrounds.get(scene.position)
                or backgrounds.get(str(scene.position))
                or background_for(scene.role, scene.position),
                on_screen_text=scene.on_screen_text,
                source_label=label,
            )
        )
        if scene.role is SceneRole.CITATION and (scene.on_screen_text or label):
            screen_texts.append(
                ScreenText(
                    start=start, end=start + duration, arabic=scene.on_screen_text, reference=label
                )
            )
        cues += cues_for_scene(
            scene.narration, start=start, duration=duration, first_index=len(cues) + 1
        )

    timeline = Timeline(
        version=TIMELINE_VERSION,
        width=width,
        height=height,
        fps=render.FPS,
        total_duration=float(voice["total_duration"]),
        audio_path=voice["audio_path"],
        subtitles_path=(align.get("paths") or [""])[0],
        scenes=scenes,
    )

    folder = media.project_dir(context.project.id, "montage")
    timeline_path = folder / "timeline.json"
    timeline_path.write_text(
        json.dumps(timeline.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )

    ass_path = folder / "incrustation.ass"
    ass_path.write_text(
        to_ass(cues, screen_texts=screen_texts, width=width, height=height), encoding="utf-8"
    )

    return {
        "timeline_path": media.relative_path(timeline_path),
        "ass_path": media.relative_path(ass_path),
        "scenes": len(scenes),
        "cues": len(cues),
        "detail": f"Timeline de {len(scenes)} scènes, {len(cues)} sous-titres incrustés.",
    }


@stage(JobStage.RENDU)
async def rendre_la_video(context: StageContext) -> dict[str, Any]:
    """Fabrique le fichier final, puis le mesure au lieu de le supposer."""
    montage = context.output_of(JobStage.MONTAGE)
    voice = context.output_of(JobStage.VOIX)
    if not montage.get("timeline_path"):
        raise StageFailed("Aucune timeline : relancez l'etape montage.")

    timeline = json.loads(
        media.absolute_path(montage["timeline_path"]).read_text(encoding="utf-8")
    )
    width, height = timeline["width"], timeline["height"]

    await replace_assets(context, [MediaKind.VIDEO, MediaKind.MINIATURE])
    work = media.project_dir(context.project.id, "rendu")

    try:
        parts = await render.render_backgrounds(
            timeline["scenes"], folder=work, width=width, height=height
        )
        silent = work / "fond-complet.mp4"
        await render.concat_video(parts, silent)

        final = work / "video.mp4"
        duration = await render.burn(
            video=silent,
            audio=media.absolute_path(voice["audio_path"]),
            ass_file=media.absolute_path(montage["ass_path"]),
            destination=final,
        )

        cover = work / "miniature.jpg"
        await render.thumbnail(final, cover, at=min(1.0, duration / 2))
        measured = await render.inspect(final)
    except media.MediaError as error:
        raise StageFailed(f"Le rendu a échoué : {error}") from error
    finally:
        for part in work.glob("fond-*.mp4"):
            part.unlink(missing_ok=True)

    # On verifie ce qui est sorti, plutot que de faire confiance aux options.
    if (measured["width"], measured["height"]) != (width, height):
        raise StageFailed(
            f"La video fait {measured['width']}x{measured['height']} au lieu de {width}x{height}."
        )
    if measured["audio_codec"] is None:
        raise StageFailed("La video est sortie sans piste audio.")

    video_asset = MediaAsset(
        project_id=context.project.id,
        kind=MediaKind.VIDEO,
        path=media.relative_path(final),
        mime_type="video/mp4",
        bytes_size=measured["bytes"],
        duration_seconds=measured["duration"],
        producer="ffmpeg",
        meta=measured,
    )
    cover_asset = MediaAsset(
        project_id=context.project.id,
        kind=MediaKind.MINIATURE,
        path=media.relative_path(cover),
        mime_type="image/jpeg",
        bytes_size=cover.stat().st_size,
        duration_seconds=None,
        producer="ffmpeg",
        meta={"source": "image de la video"},
    )
    context.session.add_all([video_asset, cover_asset])
    await context.session.flush()

    # Archivage vers le stockage objet quand il est configuré. Un échec
    # n'annule pas le rendu : la vidéo existe, elle est juste moins durable.
    archivees = await media.archive_all(context.session, context.project.id)

    return {
        **measured,
        "archivees": archivees,
        "video_path": media.relative_path(final),
        "thumbnail_path": media.relative_path(cover),
        "detail": (
            f"Vidéo {measured['width']}x{measured['height']}, "
            f"{measured['duration']:.1f} s, {measured['bytes'] // 1024} Ko."
        ),
    }
