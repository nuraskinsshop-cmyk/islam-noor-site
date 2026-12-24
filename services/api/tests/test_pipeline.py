"""La file de production : progression, echec, et reprise sans refaire.

La reprise est l'invariant qui compte : un rendu coute des minutes et de
l'argent, le relancer ne doit jamais tout recalculer.
"""

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import JobStage, JobStatus, ProjectStatus, SourceGrade, SourceKind
from app.models.source import Source
from app.services import pipeline
from app.services.pipeline.runner import STAGE_HANDLERS, StageContext, StageFailed
from tests.conftest import API, cookies_for, make_project, make_user


@pytest.fixture
def handlers() -> Iterator[dict[JobStage, Any]]:
    """Restaure le registre des etapes apres chaque test qui le modifie."""
    original = dict(STAGE_HANDLERS)
    yield STAGE_HANDLERS
    STAGE_HANDLERS.clear()
    STAGE_HANDLERS.update(original)


async def seed_source(session: AsyncSession) -> Source:
    source = Source(
        kind=SourceKind.VERSET,
        reference="2:155",
        collection="Coran",
        chapter_number=2,
        verse_number=155,
        text_arabic="نص",
        translations={"fr": "Un texte sur la patience et l'epreuve."},
        grade=SourceGrade.MUTAWATIR,
        attribution="Traduction de test",
        themes=["patience", "epreuve"],
    )
    session.add(source)
    await session.flush()
    return source


async def test_un_travail_planifie_les_etapes_implementees(session: AsyncSession) -> None:
    user = await make_user(session, email="j1@ex.com", account_id="g-j1")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    job = await pipeline.create_job(session, project=project)
    await session.commit()

    assert [step.stage for step in job.steps] == pipeline.planned_stages()
    assert all(step.status is JobStatus.EN_ATTENTE for step in job.steps)
    assert job.progress == 0.0
    assert project.status is ProjectStatus.EN_PRODUCTION


async def test_un_travail_qui_aboutit_met_le_projet_a_valider(session: AsyncSession) -> None:
    await seed_source(session)
    user = await make_user(session, email="j2@ex.com", account_id="g-j2")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)

    assert job.status is JobStatus.TERMINE
    assert job.progress == 1.0
    assert all(step.status is JobStatus.TERMINE for step in job.steps)
    await session.refresh(project)
    assert project.status is ProjectStatus.A_VALIDER


async def test_une_etape_en_echec_arrete_la_chaine(
    session: AsyncSession, handlers: dict[JobStage, Any]
) -> None:
    await seed_source(session)
    user = await make_user(session, email="j3@ex.com", account_id="g-j3")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    async def refuse(_: StageContext) -> dict[str, Any]:
        raise StageFailed("La voix off n'est pas disponible.")

    handlers[JobStage.SOURCES] = refuse
    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)

    steps = {step.stage: step for step in job.steps}
    assert job.status is JobStatus.ECHEC
    assert "voix off" in (job.error or "")
    assert steps[JobStage.SCRIPT].status is JobStatus.TERMINE
    assert steps[JobStage.SOURCES].status is JobStatus.ECHEC
    # L'etape suivante n'a pas ete tentee : la chaine s'arrete au premier refus.
    assert steps[JobStage.CONTROLE].status is JobStatus.EN_ATTENTE
    await session.refresh(project)
    assert project.status is ProjectStatus.ECHEC


async def test_la_reprise_ne_refait_pas_ce_qui_a_reussi(
    session: AsyncSession, handlers: dict[JobStage, Any]
) -> None:
    await seed_source(session)
    user = await make_user(session, email="j4@ex.com", account_id="g-j4")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    appels: list[str] = []
    original_script = handlers[JobStage.SCRIPT]

    async def compte(context: StageContext) -> dict[str, Any]:
        appels.append("script")
        return await original_script(context)

    echoue = True

    async def parfois(_: StageContext) -> dict[str, Any]:
        if echoue:
            raise StageFailed("Panne passagere.")
        return {"detail": "Finalement passe."}

    handlers[JobStage.SCRIPT] = compte
    handlers[JobStage.SOURCES] = parfois

    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)
    assert job.status is JobStatus.ECHEC
    assert appels == ["script"]

    echoue = False
    await pipeline.retry_job(session, job)
    await pipeline.run_job(session, job)

    assert job.status is JobStatus.TERMINE
    assert appels == ["script"], "l'etape deja reussie ne doit pas etre rejouee"
    assert job.attempt == 2


async def test_la_reprise_conserve_le_resultat_des_etapes_reussies(
    session: AsyncSession, handlers: dict[JobStage, Any]
) -> None:
    await seed_source(session)
    user = await make_user(session, email="j5@ex.com", account_id="g-j5")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    async def refuse(_: StageContext) -> dict[str, Any]:
        raise StageFailed("Refus.")

    handlers[JobStage.CONTROLE] = refuse
    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)

    script_output = next(s for s in job.steps if s.stage is JobStage.SCRIPT).output
    await pipeline.retry_job(session, job)

    assert next(s for s in job.steps if s.stage is JobStage.SCRIPT).output == script_output
    assert next(s for s in job.steps if s.stage is JobStage.SCRIPT).status is JobStatus.TERMINE


async def test_un_script_non_conforme_est_arrete_au_controle(
    session: AsyncSession, handlers: dict[JobStage, Any]
) -> None:
    """Le garde-fou doctrinal passe par la chaine, pas seulement par l'API."""
    user = await make_user(session, email="j6@ex.com", account_id="g-j6")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")

    # Aucune source en base : le script ne peut citer personne.
    job = await pipeline.create_job(session, project=project)
    await session.commit()
    await pipeline.run_job(session, job)

    assert job.status is JobStatus.ECHEC
    assert "corpus" in (job.error or "").lower()


async def test_le_travail_d_un_autre_est_introuvable(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    owner = await make_user(session, email="o@ex.com", account_id="g-o")
    intruder = await make_user(session, email="i@ex.com", account_id="g-i")
    project = await make_project(session, owner_id=owner.id, idea="Parler de la patience")
    await pipeline.create_job(session, project=project)
    await session.commit()

    response = await client.get(
        f"{API}/projects/{project.id}/job", headers=cookies_for(intruder)
    )

    assert response.status_code == 404


async def test_le_suivi_exige_une_session(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="s@ex.com", account_id="g-s")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")
    await session.commit()

    assert (await client.get(f"{API}/projects/{project.id}/job")).status_code == 401


async def test_sans_production_le_suivi_repond_introuvable(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="n@ex.com", account_id="g-n")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience")
    await session.commit()

    response = await client.get(
        f"{API}/projects/{project.id}/job", headers=cookies_for(user)
    )

    assert response.status_code == 404
    assert "Aucune production" in response.json()["detail"]
