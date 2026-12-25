"""Publication et mode autonome.

Le point verrouille ici est l'idempotence : une reponse perdue ne doit jamais
se traduire par deux videos publiees. Et le seuil de confiance doit retenir
ce qui ne devrait pas partir tout seul.
"""

import uuid
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.models.enums import (
    MediaKind,
    ProjectStatus,
    PublicationStatus,
    SceneRole,
    SocialPlatform,
    SourceGrade,
    SourceKind,
)
from app.models.media import MediaAsset
from app.models.publication import Publication
from app.models.script import Scene, Script
from app.models.social_account import SocialAccount
from app.models.source import SceneSource, Source
from app.services import autonomy, media, publishing
from app.services.publishing.base import PublishError, PublishResult
from app.services.scripts import load_script
from tests.conftest import make_project, make_user


class FakePublisher:
    """Connecteur de test : on compte les envois reellement partis."""

    platform = SocialPlatform.TIKTOK
    name = "faux"

    def __init__(self, *, fails: PublishError | None = None) -> None:
        self.calls = 0
        self.fails = fails

    @property
    def is_available(self) -> bool:
        return True

    async def publish(self, *, video: Path, caption: str, access_token: str) -> PublishResult:
        self.calls += 1
        if self.fails:
            raise self.fails
        return PublishResult(external_id=f"ext-{self.calls}", http_status=200)


@pytest.fixture
def publisher(monkeypatch: pytest.MonkeyPatch) -> FakePublisher:
    fake = FakePublisher()
    monkeypatch.setitem(publishing.PUBLISHERS, SocialPlatform.TIKTOK, fake)
    return fake


async def ready_project(  # type: ignore[no-untyped-def]
    session: AsyncSession,
    *,
    email: str,
    account_id: str,
    grade=SourceGrade.MUTAWATIR,
):
    """Un projet rendu, pret a publier : script conforme, video sur le disque."""
    user = await make_user(session, email=email, account_id=account_id)
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    source = Source(
        kind=SourceKind.VERSET,
        reference="2:155",
        collection="Coran",
        chapter_number=2,
        verse_number=155,
        text_arabic="نص",
        translations={"fr": "Le texte officiel de la source."},
        grade=grade,
        attribution="Traduction de test",
        themes=["patience"],
    )
    session.add(source)
    await session.flush()

    script = Script(project_id=project.id, generator="test", language="fr", is_compliant=True)
    session.add(script)
    await session.flush()
    citation = Scene(
        script_id=script.id,
        position=1,
        role=SceneRole.CITATION,
        narration="Le texte officiel de la source.",
        visual_intent="fond sobre",
        duration_seconds=8.0,
    )
    session.add(citation)
    await session.flush()
    session.add(SceneSource(scene_id=citation.id, source_id=source.id, language="fr"))
    session.add(
        Scene(
            script_id=script.id,
            position=2,
            role=SceneRole.CONCLUSION,
            narration="Une conclusion sobre et mesurée pour cette vidéo.",
            visual_intent="fond clair",
            duration_seconds=5.0,
        )
    )

    folder = media.project_dir(project.id, "rendu")
    video = folder / "video.mp4"
    video.write_bytes(b"\x00" * 2048)
    session.add(
        MediaAsset(
            project_id=project.id,
            kind=MediaKind.VIDEO,
            path=media.relative_path(video),
            mime_type="video/mp4",
            bytes_size=2048,
            duration_seconds=13.0,
            producer="ffmpeg",
        )
    )
    session.add(
        SocialAccount(
            user_id=user.id,
            platform=SocialPlatform.TIKTOK,
            platform_account_id="compte-test",
            access_token_encrypted=encrypt_token("jeton-de-test"),
        )
    )
    project.status = ProjectStatus.PRET
    project.requires_human_review = False
    await session.commit()
    return user, project


async def test_la_cle_d_idempotence_depend_du_fichier() -> None:
    projet, autre_projet = uuid.uuid4(), uuid.uuid4()
    fichier, autre_fichier = uuid.uuid4(), uuid.uuid4()
    cle = publishing.idempotency_key

    assert cle(projet, SocialPlatform.TIKTOK, fichier) == cle(
        projet, SocialPlatform.TIKTOK, fichier
    )
    assert cle(projet, SocialPlatform.TIKTOK, fichier) != cle(
        projet, SocialPlatform.TIKTOK, autre_fichier
    )
    assert cle(projet, SocialPlatform.TIKTOK, fichier) != cle(
        autre_projet, SocialPlatform.TIKTOK, fichier
    )


async def test_preparer_deux_fois_rend_le_meme_envoi(session: AsyncSession) -> None:
    _, project = await ready_project(session, email="p1@ex.com", account_id="g-p1")

    first = await publishing.prepare(session, project=project, platform=SocialPlatform.TIKTOK)
    second = await publishing.prepare(session, project=project, platform=SocialPlatform.TIKTOK)

    assert first.id == second.id
    rows = (await session.execute(select(Publication))).scalars().all()
    assert len(rows) == 1


async def test_une_video_n_est_jamais_envoyee_deux_fois(
    session: AsyncSession, publisher: FakePublisher
) -> None:
    user, project = await ready_project(session, email="p2@ex.com", account_id="g-p2")

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    await publishing.send(session, publication=publication, project=project, user_id=user.id)
    await publishing.send(session, publication=publication, project=project, user_id=user.id)

    assert publisher.calls == 1, "le second envoi doit etre sans effet"
    assert publication.status is PublicationStatus.ENVOYEE
    assert publication.external_id == "ext-1"


async def test_un_envoi_reussi_marque_le_projet_publie(
    session: AsyncSession, publisher: FakePublisher
) -> None:
    user, project = await ready_project(session, email="p3@ex.com", account_id="g-p3")

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    await publishing.send(session, publication=publication, project=project, user_id=user.id)

    assert project.status is ProjectStatus.PUBLIE
    assert publication.published_at is not None
    assert [t.succeeded for t in publication.tries] == [True]


async def test_un_echec_passager_reste_reessayable(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, project = await ready_project(session, email="p4@ex.com", account_id="g-p4")
    monkeypatch.setitem(
        publishing.PUBLISHERS,
        SocialPlatform.TIKTOK,
        FakePublisher(fails=PublishError("Service indisponible.", retryable=True)),
    )

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    await publishing.send(session, publication=publication, project=project, user_id=user.id)

    assert publication.status is PublicationStatus.EN_ATTENTE
    assert publication.attempts == 1
    assert publication.tries[0].succeeded is False


async def test_un_refus_definitif_ne_se_reessaie_pas(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, project = await ready_project(session, email="p5@ex.com", account_id="g-p5")
    monkeypatch.setitem(
        publishing.PUBLISHERS,
        SocialPlatform.TIKTOK,
        FakePublisher(fails=PublishError("Contenu refuse.", retryable=False, http_status=403)),
    )

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    await publishing.send(session, publication=publication, project=project, user_id=user.id)

    assert publication.status is PublicationStatus.ECHEC
    assert publication.tries[0].http_status == 403


async def test_on_abandonne_apres_trois_tentatives(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, project = await ready_project(session, email="p6@ex.com", account_id="g-p6")
    monkeypatch.setitem(
        publishing.PUBLISHERS,
        SocialPlatform.TIKTOK,
        FakePublisher(fails=PublishError("Panne.", retryable=True)),
    )

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    for _ in range(publishing.MAX_ATTEMPTS):
        await publishing.send(session, publication=publication, project=project, user_id=user.id)

    with pytest.raises(publishing.PublicationRefused, match="abandonné"):
        await publishing.send(session, publication=publication, project=project, user_id=user.id)


async def test_sans_compte_relie_l_envoi_est_refuse(
    session: AsyncSession, publisher: FakePublisher
) -> None:
    user, project = await ready_project(session, email="p7@ex.com", account_id="g-p7")
    account = (await session.execute(select(SocialAccount))).scalar_one()
    await session.delete(account)
    await session.flush()

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    with pytest.raises(publishing.PublicationRefused, match="Aucun compte"):
        await publishing.send(session, publication=publication, project=project, user_id=user.id)
    assert publisher.calls == 0


async def test_un_projet_en_attente_de_validation_ne_part_pas(session: AsyncSession) -> None:
    _, project = await ready_project(session, email="p8@ex.com", account_id="g-p8")
    project.requires_human_review = True
    project.status = ProjectStatus.A_VALIDER
    await session.flush()

    with pytest.raises(publishing.PublicationRefused, match="validation humaine"):
        await publishing.prepare(session, project=project, platform=SocialPlatform.TIKTOK)


async def test_sans_video_rendue_rien_ne_part(session: AsyncSession) -> None:
    user = await make_user(session, email="p9@ex.com", account_id="g-p9")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")
    project.status = ProjectStatus.PRET
    await session.flush()

    with pytest.raises(publishing.PublicationRefused, match="vidéo rendue"):
        await publishing.prepare(session, project=project, platform=SocialPlatform.TIKTOK)


# --- Mode autonome -------------------------------------------------------


async def test_le_seuil_refuse_une_source_de_degre_faible(session: AsyncSession) -> None:
    _, project = await ready_project(
        session, email="a1@ex.com", account_id="g-a1", grade=SourceGrade.DAIF
    )

    script = await load_script(session, project_id=project.id)
    verdict = autonomy.assess(script, target_duration_seconds=45)

    assert not verdict.passes
    assert any("degré" in reason for reason in verdict.reasons)


async def test_le_seuil_accepte_une_source_authentique(session: AsyncSession) -> None:
    _, project = await ready_project(
        session, email="a2@ex.com", account_id="g-a2", grade=SourceGrade.SAHIH
    )

    script = await load_script(session, project_id=project.id)
    verdict = autonomy.assess(script, target_duration_seconds=15)

    assert verdict.passes, verdict.reasons


async def test_le_seuil_refuse_un_script_sans_citation(session: AsyncSession) -> None:
    assert not autonomy.assess(None).passes


async def test_le_quota_se_decompte_et_s_epuise(session: AsyncSession) -> None:
    user = await make_user(session, email="q1@ex.com", account_id="g-q1")
    user.monthly_video_quota = 2
    user.videos_used_this_period = 0

    autonomy.consume_quota(user)
    autonomy.consume_quota(user)

    assert user.quota_remaining == 0
    with pytest.raises(autonomy.QuotaExhausted, match="Quota mensuel"):
        autonomy.consume_quota(user)


async def test_le_quota_se_renouvelle_au_changement_de_mois(session: AsyncSession) -> None:
    user = await make_user(session, email="q2@ex.com", account_id="g-q2")
    user.monthly_video_quota = 1
    user.videos_used_this_period = 1
    user.quota_period_start = date(2025, 1, 1)

    autonomy.consume_quota(user, today=date(2025, 2, 14))

    assert user.videos_used_this_period == 1
    assert user.quota_period_start == date(2025, 2, 1)


async def test_publier_dans_la_chaine_ne_bute_pas_sur_l_etat(
    session: AsyncSession, publisher: FakePublisher
) -> None:
    """Pendant la chaine le projet est EN_PRODUCTION : cela ne doit rien bloquer."""
    user, project = await ready_project(session, email="p10@ex.com", account_id="g-p10")
    project.status = ProjectStatus.EN_PRODUCTION
    await session.flush()

    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    await publishing.send(session, publication=publication, project=project, user_id=user.id)

    assert publisher.calls == 1
    assert project.status is ProjectStatus.PUBLIE


async def test_un_brouillon_ne_part_jamais(session: AsyncSession) -> None:
    _, project = await ready_project(session, email="p11@ex.com", account_id="g-p11")
    project.status = ProjectStatus.BROUILLON
    await session.flush()

    with pytest.raises(publishing.PublicationRefused, match="rendu"):
        await publishing.prepare(session, project=project, platform=SocialPlatform.TIKTOK)


async def test_la_validation_humaine_leve_la_retenue(
    session: AsyncSession, publisher: FakePublisher
) -> None:
    user, project = await ready_project(session, email="p12@ex.com", account_id="g-p12")
    project.requires_human_review = True
    project.status = ProjectStatus.A_VALIDER
    await session.flush()

    with pytest.raises(publishing.PublicationRefused, match="validation humaine"):
        await publishing.prepare(session, project=project, platform=SocialPlatform.TIKTOK)

    project.status = ProjectStatus.PRET  # ce que fait la route de validation
    await session.flush()
    publication = await publishing.prepare(
        session, project=project, platform=SocialPlatform.TIKTOK
    )
    await publishing.send(session, publication=publication, project=project, user_id=user.id)

    assert publisher.calls == 1


async def test_un_envoi_rate_ne_declasse_pas_la_video(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La vidéo est rendue : seul l'envoi a manqué, le projet reste prêt."""
    from app.models.enums import JobStage, JobStatus
    from app.models.job import JobStep, RenderJob
    from app.services.pipeline.runner import _fail

    _, project = await ready_project(session, email="p13@ex.com", account_id="g-p13")
    job = RenderJob(project_id=project.id, status=JobStatus.EN_COURS)
    session.add(job)
    await session.flush()
    step = JobStep(
        job_id=job.id, stage=JobStage.PUBLICATION, position=9, status=JobStatus.EN_COURS
    )
    session.add(step)
    await session.flush()

    await _fail(session, job, step, project, "Aucun compte relie.")

    assert job.status is JobStatus.ECHEC
    assert project.status is ProjectStatus.PRET, "la video rendue reste utilisable"
