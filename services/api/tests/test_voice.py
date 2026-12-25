"""Voix off et sous-titres.

Les tests de synthese tournent contre le vrai espeak-ng et le vrai FFmpeg :
une duree de piste simulee ne prouverait rien, et c'est precisement la duree
mesuree qui cale tout le montage.
"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import JobStage, JobStatus, MediaKind, SourceGrade, SourceKind
from app.models.media import MediaAsset
from app.models.source import Source
from app.services import media, pipeline
from app.services.subtitles import MAX_CHARS, cues_for_scene, split_text, to_srt, to_vtt
from app.services.voice import LocalVoice
from app.services.voice.base import VoiceUnavailable
from tests.conftest import make_project, make_user

espeak = pytest.mark.skipif(
    not LocalVoice().is_available, reason="espeak-ng n'est pas installe"
)


def test_aucun_fragment_ne_depasse_la_largeur() -> None:
    texte = (
        "Avant de répondre, posons l'endurance face à l'épreuve. "
        "Le Coran en parle avec des mots précis et mesurés."
    )

    fragments = split_text(texte)

    assert fragments
    assert all(len(fragment) <= MAX_CHARS for fragment in fragments)
    assert " ".join(fragments) == " ".join(texte.split())


def test_les_fragments_sont_de_longueurs_comparables() -> None:
    """Un remplissage glouton laisse une derniere ligne orpheline."""
    fragments = split_text("Une question simple : la patience dans l'épreuve ?")

    assert len(fragments) >= 2
    assert min(len(f) for f in fragments) >= MAX_CHARS // 3


def test_une_scene_se_termine_exactement_sur_sa_duree() -> None:
    """Sans cela, le decalage s'accumule de scene en scene."""
    cues = cues_for_scene(
        "Un texte assez long pour tenir sur plusieurs fragments de sous-titres.",
        start=10.0,
        duration=6.0,
        first_index=1,
    )

    assert cues[0].start == 10.0
    assert cues[-1].end == 16.0
    # Les bornes se touchent : aucun trou, aucun recouvrement.
    for before, after in zip(cues, cues[1:], strict=False):
        assert before.end == after.start


def test_les_indices_se_suivent() -> None:
    first = cues_for_scene("Un premier texte de scene.", start=0, duration=3, first_index=1)
    second = cues_for_scene(
        "Un second texte de scene.", start=3, duration=3, first_index=len(first) + 1
    )

    assert [c.index for c in first + second] == list(range(1, len(first) + len(second) + 1))


def test_le_format_srt_est_conforme() -> None:
    cues = cues_for_scene("Un texte de test.", start=1.5, duration=2.0, first_index=1)

    rendu = to_srt(cues)

    assert rendu.startswith("1\n")
    assert "00:00:01,500 --> 00:00:03,500" in rendu


def test_le_format_vtt_est_conforme() -> None:
    cues = cues_for_scene("Un texte de test.", start=0, duration=2.0, first_index=1)

    rendu = to_vtt(cues)

    assert rendu.startswith("WEBVTT\n\n")
    assert "00:00:00.000 --> 00:00:02.000" in rendu


def test_un_texte_vide_ne_produit_aucun_sous_titre() -> None:
    assert cues_for_scene("", start=0, duration=5, first_index=1) == []
    assert cues_for_scene("Un texte.", start=0, duration=0, first_index=1) == []


@espeak
async def test_la_voix_locale_produit_une_piste_mesurable(tmp_path) -> None:  # type: ignore[no-untyped-def]
    destination = tmp_path / "essai.m4a"

    clip = await LocalVoice().synthesize(
        text="Ceci est un essai de synthèse vocale en français.",
        language="fr",
        destination=destination,
    )

    assert destination.exists()
    assert clip.duration_seconds > 1.0, "une phrase ne peut pas durer moins d'une seconde"
    assert clip.provider == "espeak-ng"
    # La duree annoncee est celle du fichier, pas une estimation.
    assert abs(clip.duration_seconds - await media.probe_duration(destination)) < 0.01


async def test_un_moteur_indisponible_le_dit_clairement(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        "app.services.voice.local.tool_available", lambda _: False
    )

    with pytest.raises(VoiceUnavailable, match="espeak-ng"):
        await LocalVoice().synthesize(
            text="Un texte.", language="fr", destination=tmp_path / "x.m4a"
        )


@espeak
async def test_la_chaine_complete_produit_voix_et_sous_titres(session: AsyncSession) -> None:
    session.add(
        Source(
            kind=SourceKind.VERSET,
            reference="2:155",
            collection="Coran",
            chapter_number=2,
            verse_number=155,
            text_arabic="نص",
            translations={"fr": "Un texte de test sur la patience et l'épreuve."},
            grade=SourceGrade.MUTAWATIR,
            attribution="Traduction de test",
            themes=["patience", "epreuve"],
        )
    )
    user = await make_user(session, email="v1@ex.com", account_id="g-v1")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)

    steps = {step.stage: step for step in job.steps}
    assert job.status is JobStatus.TERMINE, job.error
    assert steps[JobStage.VOIX].status is JobStatus.TERMINE
    assert steps[JobStage.ALIGNEMENT].status is JobStatus.TERMINE

    voix = steps[JobStage.VOIX].output
    assert voix["total_duration"] > 5.0
    assert len(voix["timings"]) == voix["scenes"]
    # Les scenes s'enchainent sans trou : chaque debut suit la fin precedente.
    for before, after in zip(voix["timings"], voix["timings"][1:], strict=False):
        assert abs((before["start"] + before["duration"]) - after["start"]) < 0.01

    # Les sous-titres se terminent avec la voix.
    assert abs(steps[JobStage.ALIGNEMENT].output["end"] - voix["total_duration"]) < 0.1

    assets = (await session.execute(__import__("sqlalchemy").select(MediaAsset))).scalars().all()
    kinds = {asset.kind for asset in assets}
    assert MediaKind.VOIX in kinds
    assert MediaKind.AUDIO in kinds
    assert MediaKind.SOUS_TITRES in kinds
    for asset in assets:
        assert media.absolute_path(asset.path).exists(), f"{asset.path} manque sur le disque"
        assert asset.bytes_size > 0
