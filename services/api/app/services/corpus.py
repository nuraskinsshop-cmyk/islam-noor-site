"""Import et recherche du corpus de sources verifiees."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SourceGrade, SourceKind
from app.models.source import Source
from app.services.themes import detect_themes

SURAH_COUNT = 114
QURAN_VERSE_COUNT = 6236


class CorpusImportError(Exception):
    """Le jeu de donnees fourni n'a pas la forme attendue."""


def _verses_from_edition(payload: dict[str, Any], label: str) -> dict[tuple[int, int], str]:
    """Extrait {(sourate, verset): texte} d'une edition au format quran-api."""
    verses = payload.get("quran")
    if not isinstance(verses, list) or not verses:
        raise CorpusImportError(f"L'edition {label} ne contient pas de liste 'quran'.")

    extracted: dict[tuple[int, int], str] = {}
    for entry in verses:
        try:
            key = (int(entry["chapter"]), int(entry["verse"]))
            extracted[key] = str(entry["text"]).strip()
        except (KeyError, TypeError, ValueError) as error:
            raise CorpusImportError(f"Verset illisible dans {label}: {entry!r}") from error
    return extracted


async def import_quran(
    session: AsyncSession,
    *,
    arabic: dict[str, Any],
    french: dict[str, Any],
    chapter_names: dict[int, str] | None = None,
) -> int:
    """Importe le Coran depuis deux editions publiees, arabe et francaise.

    Idempotent : reimporter met a jour les textes sans dupliquer les lignes.
    Renvoie le nombre de versets ecrits.
    """
    arabic_verses = _verses_from_edition(arabic, "arabe")
    french_verses = _verses_from_edition(french, "francaise")

    if not french_verses:
        raise CorpusImportError("L'edition francaise est vide.")

    names = chapter_names or {}
    rows: list[dict[str, Any]] = []

    for (chapter, verse), french_text in sorted(french_verses.items()):
        rows.append(
            {
                "id": uuid.uuid4(),
                "kind": SourceKind.VERSET,
                "reference": f"{chapter}:{verse}",
                "collection": "Coran",
                "chapter_number": chapter,
                "verse_number": verse,
                "chapter_name": names.get(chapter),
                "text_arabic": arabic_verses.get((chapter, verse)),
                "translations": {"fr": french_text},
                "grade": SourceGrade.MUTAWATIR,
                "attribution": "Traduction Muhammad Hamidullah",
                "themes": detect_themes(french_text),
            }
        )

    # Ecriture par lots : 6236 lignes en une seule transaction, sans ORM.
    written = 0
    for start in range(0, len(rows), 500):
        batch = rows[start : start + 500]
        statement = insert(Source).values(batch)
        statement = statement.on_conflict_do_update(
            constraint="uq_source_kind_reference",
            set_={
                "text_arabic": statement.excluded.text_arabic,
                "translations": statement.excluded.translations,
                "themes": statement.excluded.themes,
                "chapter_name": statement.excluded.chapter_name,
            },
        )
        await session.execute(statement)
        written += len(batch)

    await _refresh_search_index(session)
    return written


async def _refresh_search_index(session: AsyncSession) -> None:
    """Recalcule l'index plein texte francais pour les lignes qui en manquent."""
    await session.execute(
        update(Source)
        .where(Source.translations["fr"].astext.isnot(None))
        .values(search_fr=func.to_tsvector("french", Source.translations["fr"].astext))
    )


def _text_condition(query: str, *, broaden: bool) -> Any:
    """Condition de recherche textuelle.

    `plainto_tsquery` exige que *tous* les mots soient presents dans le meme
    verset. C'est la bonne precision par defaut, mais trop strict pour une barre
    de recherche : en seconde passe, on accepte les versets contenant l'un des
    mots, classes par pertinence.
    """
    reference_match = Source.reference == query
    if not broaden:
        return or_(
            Source.search_fr.op("@@")(func.plainto_tsquery("french", query)),
            reference_match,
        )

    words = [word for word in query.split() if len(word) > 2]
    if not words:
        return reference_match
    return or_(
        reference_match,
        *[Source.search_fr.op("@@")(func.plainto_tsquery("french", word)) for word in words],
    )


def _apply_filters(
    statement: Select[Any],
    *,
    query: str | None,
    kind: SourceKind | None,
    theme: str | None,
    grade: SourceGrade | None,
    broaden: bool = False,
) -> Select[Any]:
    if kind is not None:
        statement = statement.where(Source.kind == kind)
    if grade is not None:
        statement = statement.where(Source.grade == grade)
    if theme:
        statement = statement.where(Source.themes.contains([theme]))
    if query and query.strip():
        statement = statement.where(_text_condition(query.strip(), broaden=broaden))
    return statement


async def search_sources(
    session: AsyncSession,
    *,
    query: str | None = None,
    kind: SourceKind | None = None,
    theme: str | None = None,
    grade: SourceGrade | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[Sequence[Source], int]:
    """Recherche plein texte francaise, filtrable par nature, theme et degre.

    Deux passes : d'abord tous les mots, puis l'un des mots si rien ne sort.
    L'utilisateur obtient la precision quand elle existe, des resultats sinon.
    """
    cleaned = (query or "").strip()

    def filtered(statement: Select[Any], *, broaden: bool) -> Select[Any]:
        return _apply_filters(
            statement, query=query, kind=kind, theme=theme, grade=grade, broaden=broaden
        )

    broaden = False
    total = await session.scalar(filtered(select(func.count()).select_from(Source), broaden=False))
    if not total and cleaned and len(cleaned.split()) > 1:
        broaden = True
        total = await session.scalar(
            filtered(select(func.count()).select_from(Source), broaden=True)
        )

    statement = filtered(select(Source), broaden=broaden)
    if cleaned:
        # Les resultats les plus pertinents d'abord, puis l'ordre canonique.
        statement = statement.order_by(
            func.ts_rank(Source.search_fr, func.plainto_tsquery("french", cleaned)).desc()
        )
    statement = statement.order_by(Source.chapter_number, Source.verse_number)

    result = await session.execute(statement.limit(limit).offset(offset))
    return result.scalars().all(), int(total or 0)


async def get_source(session: AsyncSession, source_id: uuid.UUID) -> Source | None:
    return await session.get(Source, source_id)


async def get_sources_by_ids(
    session: AsyncSession, source_ids: Sequence[uuid.UUID]
) -> list[Source]:
    if not source_ids:
        return []
    result = await session.execute(select(Source).where(Source.id.in_(source_ids)))
    return list(result.scalars().all())


async def count_sources(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(Source)) or 0)
