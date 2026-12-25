"""Construction d'un script a partir d'un plan, puis controle de conformite."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import SceneRole
from app.models.project import Project
from app.models.script import Scene, Script
from app.models.source import SceneSource, Source
from app.services.compliance import check_script
from app.services.corpus import get_sources_by_ids, search_sources
from app.services.planner import PlannedScript, ScriptPlanner, SourceCandidate, get_planner
from app.services.themes import detect_themes, search_terms

CANDIDATE_LIMIT = 12


class ScriptBuildError(Exception):
    """Le script n'a pas pu etre construit."""


async def collect_candidates(
    session: AsyncSession, *, idea: str, language: str, limit: int = CANDIDATE_LIMIT
) -> list[SourceCandidate]:
    """Sources plausibles pour une idee, les plus pertinentes d'abord.

    L'ordre compte : le planificateur retient en pratique les premieres. On
    place donc d'abord les versets que la recherche plein texte classe par
    pertinence, puis ceux qui partagent le plus de themes avec l'idee.

    Le planificateur ne voit que cette liste : il ne peut pas inventer une source.
    """
    found: dict[uuid.UUID, Source] = {}
    # « Explique la patience dans l'epreuve » -> « patience epreuve » : sans ce
    # nettoyage, le verbe de consigne domine la recherche plein texte.
    terms = search_terms(idea)
    idea_themes = set(detect_themes(idea))

    # 1. Le meilleur signal : etiquete sur le theme *et* textuellement proche.
    for theme in sorted(idea_themes):
        rows, _ = await search_sources(session, query=terms, theme=theme, limit=limit)
        for row in rows:
            found.setdefault(row.id, row)

    # 2. Puis le theme seul, les versets qui en partagent le plus d'abord.
    if idea_themes and len(found) < limit:
        by_overlap: list[tuple[int, Source]] = []
        for theme in sorted(idea_themes):
            rows, _ = await search_sources(session, theme=theme, limit=limit * 2)
            by_overlap += [
                (len(idea_themes & set(row.themes)), row) for row in rows if row.id not in found
            ]
        for _, source in sorted(by_overlap, key=lambda pair: -pair[0]):
            found.setdefault(source.id, source)
            if len(found) >= limit:
                break

    # 3. En dernier recours, la recherche textuelle seule.
    if len(found) < limit and terms:
        rows, _ = await search_sources(session, query=terms, limit=limit)
        for row in rows:
            found.setdefault(row.id, row)

    return [
        SourceCandidate(
            id=source.id,
            label=source.label,
            text=source.text_in(language) or source.text_in("fr") or "",
            themes=list(source.themes),
        )
        for source in list(found.values())[:limit]
    ]


async def generate_script(
    session: AsyncSession, *, project: Project, planner: ScriptPlanner | None = None
) -> Script:
    """Genere, ecrit et controle le script d'un projet.

    Remplace un script existant : regenerer est une operation normale.
    """
    engine = planner or get_planner()
    candidates = await collect_candidates(
        session, idea=project.idea, language=project.language
    )
    if not candidates:
        raise ScriptBuildError(
            "Aucune source du corpus ne correspond a cette idee. "
            "Importez le corpus ou reformulez l'idee."
        )

    plan = await engine.plan(
        idea=project.idea,
        language=project.language,
        target_duration_seconds=project.target_duration_seconds,
        tone=project.tone,
        candidates=candidates,
    )

    await session.execute(delete(Script).where(Script.project_id == project.id))
    await session.flush()

    script = await _persist(session, project=project, plan=plan)
    verdict = check_script(script, target_duration_seconds=project.target_duration_seconds)
    script.is_compliant = verdict.is_compliant
    script.compliance_notes = verdict.notes
    await session.flush()
    return script


async def _persist(
    session: AsyncSession, *, project: Project, plan: PlannedScript
) -> Script:
    script = Script(
        project_id=project.id, generator=plan.generator, language=plan.language
    )
    session.add(script)
    await session.flush()

    referenced = [s.source_id for s in plan.scenes if s.source_id]
    sources = {source.id: source for source in await get_sources_by_ids(session, referenced)}

    position = 0
    for planned in plan.scenes:
        source = sources.get(planned.source_id) if planned.source_id else None

        if planned.role is SceneRole.CITATION:
            if source is None:
                continue  # Une citation sans source n'est jamais ecrite.
            # Le texte vient de la base, jamais du planificateur.
            narration = source.text_in(plan.language) or source.text_in("fr") or ""
            on_screen = source.text_arabic
        else:
            narration = planned.narration.strip()
            on_screen = None

        if not narration:
            continue

        position += 1
        scene = Scene(
            script_id=script.id,
            position=position,
            role=planned.role,
            narration=narration,
            on_screen_text=on_screen,
            visual_intent=planned.visual_intent,
            duration_seconds=planned.duration_seconds
            if planned.role is not SceneRole.CITATION
            else _duration_for(narration),
        )
        session.add(scene)
        await session.flush()

        if source is not None:
            session.add(
                SceneSource(scene_id=scene.id, source_id=source.id, language=plan.language)
            )

    await session.flush()
    return await load_script(session, project_id=project.id) or script


def _duration_for(text: str) -> float:
    from app.services.planner import estimate_duration

    return estimate_duration(text)


async def load_script(session: AsyncSession, *, project_id: uuid.UUID) -> Script | None:
    """Charge un script avec ses scenes et leurs sources, en une requete."""
    result = await session.execute(
        select(Script)
        .where(Script.project_id == project_id)
        .options(selectinload(Script.scenes).selectinload(Scene.sources))
    )
    return result.scalar_one_or_none()
