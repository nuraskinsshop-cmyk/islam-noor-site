"""Visuels, timeline et rendu.

Le rendu complet tourne contre le vrai FFmpeg et la video produite est
mesuree : c'est la seule maniere de prouver qu'un fichier jouable sort.
"""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    JobStage,
    JobStatus,
    MediaKind,
    SceneRole,
    SourceGrade,
    SourceKind,
)
from app.models.media import MediaAsset
from app.models.source import Source
from app.services import media, pipeline
from app.services.subtitles import ScreenText, cues_for_scene, to_ass, visual_length
from app.services.visuals import VisualRejected, background_for, check_visual_intent
from app.services.voice import LocalVoice
from tests.conftest import make_project, make_user

rendu = pytest.mark.skipif(
    not (LocalVoice().is_available and media.tool_available("ffmpeg")),
    reason="espeak-ng ou ffmpeg absent",
)


@pytest.mark.parametrize(
    "intention",
    [
        "un visage serein en gros plan",
        "une silhouette qui marche dans le desert",
        "le Prophète entouré de ses compagnons",
        "a person reading at sunset",
    ],
)
def test_toute_figuration_est_refusee(intention: str) -> None:
    with pytest.raises(VisualRejected):
        check_visual_intent(intention)


@pytest.mark.parametrize(
    "intention",
    [
        "fond sobre, texte centré, entrée lente",
        "dégradé calme, géométrie discrète",
        "fond foncé, citation centrée, référence visible",
    ],
)
def test_les_visuels_abstraits_passent(intention: str) -> None:
    check_visual_intent(intention)  # ne doit rien lever


def test_les_fonds_sont_calcules_et_stables() -> None:
    """Un fond genere n'a ni licence ni provenance a verifier."""
    first = background_for(SceneRole.CITATION, 3)
    again = background_for(SceneRole.CITATION, 3)

    assert first == again, "le meme projet doit donner le meme fond"
    assert first["type"] == "degrade"
    assert background_for(SceneRole.ACCROCHE, 1) != first


def test_la_largeur_visuelle_ignore_les_diacritiques() -> None:
    """Les harakat comptent dans len() sans occuper de place a l'ecran."""
    nu = "قال"
    avec_signes = "قَالَ"

    assert len(avec_signes) > len(nu)
    assert visual_length(avec_signes) == visual_length(nu) == 3


def test_le_fichier_ass_porte_les_deux_styles() -> None:
    cues = cues_for_scene("Une narration française.", start=0, duration=3, first_index=1)

    rendu_ass = to_ass(
        cues, screen_texts=[ScreenText(0, 3, "وَلَنَبۡلُوَنَّكُم", "Coran 2:155")]
    )

    assert "Style: Verset" in rendu_ass
    assert "Style: Narration" in rendu_ass
    assert ",Verset,," in rendu_ass
    assert ",Narration,," in rendu_ass
    assert "Coran 2:155" in rendu_ass


def test_le_fichier_ass_neutralise_les_commandes() -> None:
    """Un texte ne doit jamais pouvoir piloter le moteur de rendu."""
    cues = cues_for_scene("Texte {\\pos(0,0)} suspect", start=0, duration=2, first_index=1)

    rendu_ass = to_ass(cues)

    assert "{\\pos" not in rendu_ass
    assert "\\pos" not in rendu_ass


@rendu
async def test_la_chaine_produit_une_video_jouable(session: AsyncSession) -> None:
    session.add(
        Source(
            kind=SourceKind.VERSET,
            reference="2:155",
            collection="Coran",
            chapter_number=2,
            verse_number=155,
            text_arabic="وَلَنَبۡلُوَنَّكُم بِشَیۡءࣲ مِّنَ ٱلۡخَوۡفِ",
            translations={"fr": "Un texte de test sur la patience et l'épreuve."},
            grade=SourceGrade.MUTAWATIR,
            attribution="Traduction de test",
            themes=["patience", "epreuve"],
        )
    )
    user = await make_user(session, email="r1@ex.com", account_id="g-r1")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)

    steps = {step.stage: step for step in job.steps}
    assert job.status is JobStatus.TERMINE, job.error

    # La timeline decrit la video entierement : elle doit se relire seule.
    timeline_path = media.absolute_path(steps[JobStage.MONTAGE].output["timeline_path"])
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    assert timeline["width"] == 1080
    assert timeline["height"] == 1920
    assert len(timeline["scenes"]) == steps[JobStage.MONTAGE].output["scenes"]
    # Les scenes se suivent sans trou.
    for before, after in zip(timeline["scenes"], timeline["scenes"][1:], strict=False):
        assert abs((before["start"] + before["duration"]) - after["start"]) < 0.01

    mesure = steps[JobStage.RENDU].output
    assert (mesure["width"], mesure["height"]) == (1080, 1920)
    assert mesure["video_codec"] == "h264"
    assert mesure["audio_codec"] == "aac", "une video muette n'est pas publiable"
    assert mesure["bytes"] > 100_000

    # La video dure ce que dure la voix, a la marge d'encodage pres.
    voix = steps[JobStage.VOIX].output["total_duration"]
    assert abs(mesure["duration"] - voix) < 1.0

    result = await session.execute(select(MediaAsset).where(MediaAsset.kind == MediaKind.VIDEO))
    asset = result.scalar_one()
    assert media.absolute_path(asset.path).exists()
    assert asset.duration_seconds == mesure["duration"]

    cover = await session.execute(
        select(MediaAsset).where(MediaAsset.kind == MediaKind.MINIATURE)
    )
    assert media.absolute_path(cover.scalar_one().path).exists()


@rendu
async def test_relancer_le_rendu_ne_refait_pas_la_voix(session: AsyncSession) -> None:
    """Le rendu est l'etape la plus couteuse : la reprise doit vraiment servir."""
    session.add(
        Source(
            kind=SourceKind.VERSET,
            reference="2:156",
            collection="Coran",
            chapter_number=2,
            verse_number=156,
            text_arabic="نص",
            translations={"fr": "Un texte de test sur la patience."},
            grade=SourceGrade.MUTAWATIR,
            attribution="Traduction de test",
            themes=["patience"],
        )
    )
    user = await make_user(session, email="r2@ex.com", account_id="g-r2")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)
    assert job.status is JobStatus.TERMINE, job.error

    voix_avant = next(s for s in job.steps if s.stage is JobStage.VOIX).finished_at
    await pipeline.retry_job(session, job)
    await pipeline.run_job(session, job)

    voix_apres = next(s for s in job.steps if s.stage is JobStage.VOIX).finished_at
    assert voix_apres == voix_avant, "la voix deja produite ne doit pas etre refaite"
