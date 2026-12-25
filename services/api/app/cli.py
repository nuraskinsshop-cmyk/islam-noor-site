"""Commandes d'administration.

Usage :
    python -m app.cli import-quran [--cache-dir DIR]
    python -m app.cli corpus-stats
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.services.corpus import (
    QURAN_VERSE_COUNT,
    CorpusImportError,
    count_sources,
    import_quran,
)

settings = get_settings()
DEFAULT_CACHE = Path.home() / ".cache" / "noor-corpus"


def _read_cached(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    print(f"  {path.name}: cache ({path.stat().st_size // 1024} Ko)")
    parsed: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return parsed


def _write_cache(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


async def _load(url: str, cache: Path, name: str) -> dict[str, Any]:
    """Telecharge un jeu de donnees, avec cache disque pour ne pas refaire le reseau.

    Les acces disque passent par un thread : ces fichiers pesent plusieurs Mo
    et bloqueraient la boucle asyncio.
    """
    path = cache / name
    cached = await asyncio.to_thread(_read_cached, path)
    if cached is not None:
        return cached

    print(f"  {name}: telechargement…")
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        response = await client.get(url)
    if response.status_code != httpx.codes.OK:
        raise CorpusImportError(f"{url} a repondu {response.status_code}.")

    await asyncio.to_thread(_write_cache, path, response.content)
    parsed: dict[str, Any] = response.json()
    return parsed


def _chapter_names(info: dict[str, Any]) -> dict[int, str]:
    names: dict[int, str] = {}
    for chapter in info.get("chapters", []):
        try:
            names[int(chapter["chapter"])] = str(chapter["name"])
        except (KeyError, TypeError, ValueError):
            continue
    return names


async def command_import_quran(cache_dir: Path) -> int:
    print("Import du Coran")
    arabic = await _load(settings.corpus_quran_arabic_url, cache_dir, "quran-ar.json")
    french = await _load(settings.corpus_quran_french_url, cache_dir, "quran-fr.json")
    info = await _load(settings.corpus_quran_info_url, cache_dir, "quran-info.json")

    async with SessionFactory() as session:
        written = await import_quran(
            session, arabic=arabic, french=french, chapter_names=_chapter_names(info)
        )
        await session.commit()
        total = await count_sources(session)

    print(f"  {written} versets importes, {total} sources en base")
    if written != QURAN_VERSE_COUNT:
        print(
            f"  ATTENTION: {written} versets au lieu de {QURAN_VERSE_COUNT} attendus.",
            file=sys.stderr,
        )
        return 1
    return 0


async def command_corpus_stats() -> int:
    from sqlalchemy import func, select

    from app.models.source import Source

    async with SessionFactory() as session:
        total = await count_sources(session)
        by_kind = (
            await session.execute(select(Source.kind, func.count()).group_by(Source.kind))
        ).all()
        indexed = await session.scalar(
            select(func.count()).select_from(Source).where(Source.search_fr.isnot(None))
        )

    print(f"Sources: {total}")
    for kind, count in by_kind:
        print(f"  {kind}: {count}")
    print(f"  indexees pour la recherche: {indexed}")
    return 0


async def command_verifier_corpus() -> int:
    """Controle d'integrite, a lancer apres chaque import."""
    from app.services.corpus_integrity import verifier

    async with SessionFactory() as session:
        rapport = await verifier(session)

    print(rapport.resume())
    return 0 if rapport.intact else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="Administration Noor Studio")
    sub = parser.add_subparsers(dest="command", required=True)

    importer = sub.add_parser("import-quran", help="Importer le Coran dans le corpus")
    importer.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)

    sub.add_parser("corpus-stats", help="Etat du corpus")
    sub.add_parser(
        "verifier-corpus",
        help="Comparer le corpus au decoupage canonique (sortie non nulle si incomplet)",
    )

    args = parser.parse_args()
    if args.command == "import-quran":
        return asyncio.run(command_import_quran(args.cache_dir))
    if args.command == "verifier-corpus":
        return asyncio.run(command_verifier_corpus())
    return asyncio.run(command_corpus_stats())


if __name__ == "__main__":
    raise SystemExit(main())
