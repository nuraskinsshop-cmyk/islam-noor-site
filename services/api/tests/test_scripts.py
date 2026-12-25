"""Le script se genere, et aucune citation n'echappe au corpus.

Ces tests verrouillent l'invariant central du produit : le texte d'une
citation vient de la base, jamais du planificateur.
"""

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SceneRole, SourceGrade, SourceKind
from app.models.source import Source
from app.services.compliance import check_script
from app.services.planner import PlannedScene, PlannedScript, SourceCandidate
from app.services.scripts import collect_candidates, generate_script, load_script
from app.services.themes import search_terms
from tests.conftest import make_project, make_user


class FakePlanner:
    """Planificateur de test : on controle exactement ce qu'il propose."""

    name = "test"

    def __init__(self, scenes: list[PlannedScene]) -> None:
        self._scenes = scenes
        self.seen: list[SourceCandidate] = []

    @property
    def is_available(self) -> bool:
        return True

    async def plan(self, *, candidates: list[SourceCandidate], **_: object) -> PlannedScript:
        self.seen = candidates
        return PlannedScript(generator=self.name, language="fr", scenes=self._scenes)


async def add_source(
    session: AsyncSession, *, reference: str, text: str, themes: list[str]
) -> Source:
    source = Source(
        kind=SourceKind.VERSET,
        reference=reference,
        collection="Coran",
        chapter_number=int(reference.split(":")[0]),
        verse_number=int(reference.split(":")[1]),
        text_arabic="نص",
        translations={"fr": text},
        grade=SourceGrade.MUTAWATIR,
        attribution="Traduction de test",
        themes=themes,
    )
    session.add(source)
    await session.flush()
    return source


async def test_le_texte_cite_vient_de_la_base(session: AsyncSession) -> None:
    """Le planificateur propose un texte faux : c'est celui de la base qui sort."""
    source = await add_source(
        session, reference="2:1", text="Le texte officiel de la source.", themes=["patience"]
    )
    user = await make_user(session, email="a@ex.com", account_id="g-a")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience ici")

    planner = FakePlanner(
        [
            PlannedScene(
                role=SceneRole.CITATION,
                narration="Un texte invente par le modele.",
                visual_intent="fond sobre",
                source_id=source.id,
            ),
            PlannedScene(SceneRole.CONCLUSION, "Une conclusion neutre.", "fond clair"),
        ]
    )
    script = await generate_script(session, project=project, planner=planner)

    citation = next(s for s in script.scenes if s.role is SceneRole.CITATION)
    assert citation.narration == "Le texte officiel de la source."
    assert citation.narration != "Un texte invente par le modele."
    assert citation.sources[0].id == source.id
    assert script.is_compliant


async def test_une_citation_sans_source_n_est_jamais_ecrite(session: AsyncSession) -> None:
    await add_source(session, reference="2:2", text="Texte sur la patience.", themes=["patience"])
    user = await make_user(session, email="b@ex.com", account_id="g-b")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience ici")

    planner = FakePlanner(
        [
            PlannedScene(SceneRole.CITATION, "Allah a dit ceci, selon moi.", "fond", None),
            PlannedScene(SceneRole.CONCLUSION, "Une conclusion neutre.", "fond clair"),
        ]
    )
    script = await generate_script(session, project=project, planner=planner)

    assert all(s.role is not SceneRole.CITATION for s in script.scenes)
    # Et le script est refuse, puisqu'il ne repose sur aucune source.
    assert not script.is_compliant
    assert "Aucune scene de citation" in (script.compliance_notes or "")


async def test_une_citation_deguisee_hors_scene_de_citation_est_refusee(
    session: AsyncSession,
) -> None:
    source = await add_source(
        session, reference="2:3", text="Le texte officiel.", themes=["patience"]
    )
    user = await make_user(session, email="c@ex.com", account_id="g-c")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience ici")

    planner = FakePlanner(
        [
            PlannedScene(SceneRole.CITATION, "", "fond", source.id),
            PlannedScene(
                SceneRole.EXPLICATION,
                "Le Prophete a dit : «ceci est une phrase que personne n'a verifiee».",
                "fond clair",
            ),
        ]
    )
    script = await generate_script(session, project=project, planner=planner)

    assert not script.is_compliant
    assert "guillemets" in (script.compliance_notes or "")


async def test_le_planificateur_ne_voit_que_des_sources_reelles(
    session: AsyncSession,
) -> None:
    source = await add_source(
        session, reference="2:4", text="Un texte sur la patience.", themes=["patience"]
    )
    user = await make_user(session, email="d@ex.com", account_id="g-d")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience ici")

    planner = FakePlanner([PlannedScene(SceneRole.CITATION, "", "fond", source.id)])
    await generate_script(session, project=project, planner=planner)

    assert [c.id for c in planner.seen] == [source.id]


async def test_un_identifiant_de_source_invente_est_ignore(session: AsyncSession) -> None:
    await add_source(session, reference="2:5", text="Un texte patience.", themes=["patience"])
    user = await make_user(session, email="e@ex.com", account_id="g-e")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience ici")

    planner = FakePlanner(
        [
            PlannedScene(SceneRole.CITATION, "", "fond", uuid.uuid4()),
            PlannedScene(SceneRole.CONCLUSION, "Une conclusion.", "fond"),
        ]
    )
    script = await generate_script(session, project=project, planner=planner)

    assert all(s.role is not SceneRole.CITATION for s in script.scenes)


async def test_regenerer_remplace_le_script(session: AsyncSession) -> None:
    source = await add_source(
        session, reference="2:6", text="Un texte patience.", themes=["patience"]
    )
    user = await make_user(session, email="f@ex.com", account_id="g-f")
    project = await make_project(session, owner_id=user.id, idea="Parler de la patience ici")

    first = FakePlanner([PlannedScene(SceneRole.CITATION, "", "fond", source.id)])
    await generate_script(session, project=project, planner=first)
    second = FakePlanner(
        [
            PlannedScene(SceneRole.CITATION, "", "fond", source.id),
            PlannedScene(SceneRole.CONCLUSION, "Une autre fin.", "fond"),
        ]
    )
    await generate_script(session, project=project, planner=second)
    await session.commit()

    script = await load_script(session, project_id=project.id)
    assert script is not None
    assert len(script.scenes) == 2, "l'ancien script doit disparaitre, pas s'additionner"


async def test_sans_source_correspondante_la_generation_echoue_clairement(
    session: AsyncSession,
) -> None:
    user = await make_user(session, email="g@ex.com", account_id="g-g")
    project = await make_project(session, owner_id=user.id, idea="Une idee sans corpus charge")

    with pytest.raises(Exception, match="corpus"):
        await generate_script(session, project=project, planner=FakePlanner([]))


async def test_les_mots_de_consigne_sont_retires_de_la_recherche() -> None:
    assert search_terms("Explique la patience dans l'epreuve") == "patience epreuve"
    assert search_terms("Un rappel sur la gratitude") == "gratitude"


async def test_les_candidats_sont_classes_par_pertinence(session: AsyncSession) -> None:
    await add_source(session, reference="3:1", text="Un texte sans rapport.", themes=["mort"])
    attendu = await add_source(
        session, reference="3:2", text="Un texte sur la patience.", themes=["patience"]
    )

    candidates = await collect_candidates(
        session, idea="Explique la patience", language="fr", limit=5
    )

    assert candidates[0].id == attendu.id


async def test_un_script_vide_est_refuse(session: AsyncSession) -> None:
    from app.models.script import Script

    verdict = check_script(Script(project_id=uuid.uuid4(), generator="x", language="fr"))

    assert not verdict.is_compliant
    assert "aucune scene" in verdict.notes.lower()
