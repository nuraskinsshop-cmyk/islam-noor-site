"""Le corpus s'importe sans doublon, et la recherche trouve ce qu'on lui demande.

Les textes utilises ici sont volontairement fictifs : les tests verifient la
mecanique d'import et de recherche, jamais le contenu des Ecritures.
"""

from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.corpus import count_sources, import_quran, search_sources
from app.services.themes import detect_themes
from tests.conftest import API, cookies_for, make_user


def edition(*verses: tuple[int, int, str]) -> dict[str, Any]:
    return {"quran": [{"chapter": c, "verse": v, "text": t} for c, v, t in verses]}


FRENCH = edition(
    (1, 1, "Un texte de test qui parle de patience et d'endurance."),
    (1, 2, "Un texte de test qui parle de gratitude et de bienfaits."),
    (2, 1, "Un texte de test sur la justice et l'equite entre les gens."),
)
ARABIC = edition((1, 1, "نص تجريبي"), (1, 2, "نص ثان"), (2, 1, "نص ثالث"))


async def test_l_import_cree_les_sources(session: AsyncSession) -> None:
    written = await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()

    assert written == 3
    assert await count_sources(session) == 3


async def test_reimporter_ne_duplique_pas(session: AsyncSession) -> None:
    await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()
    await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()

    assert await count_sources(session) == 3, "l'import doit etre idempotent"


async def test_l_import_rattache_l_arabe_et_la_reference(session: AsyncSession) -> None:
    await import_quran(session, arabic=ARABIC, french=FRENCH, chapter_names={1: "Al-Faatiha"})
    await session.commit()

    found, _ = await search_sources(session, query="1:1")
    source = found[0]
    assert source.reference == "1:1"
    assert source.text_arabic == "نص تجريبي"
    assert source.label == "Coran 1:1 (Al-Faatiha)"
    assert source.attribution is not None, "l'attribution de la traduction est obligatoire"


async def test_la_recherche_par_reference_est_exacte(session: AsyncSession) -> None:
    await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()

    found, total = await search_sources(session, query="2:1")

    assert total == 1
    assert found[0].reference == "2:1"


async def test_la_recherche_a_deux_mots_sans_resultat_est_elargie(
    session: AsyncSession,
) -> None:
    """Aucun verset ne contient les deux mots : l'utilisateur obtient quand meme
    les versets qui contiennent l'un des deux, plutot qu'une page vide."""
    await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()

    _, strict = await search_sources(session, query="patience")
    _, both = await search_sources(session, query="patience gratitude")

    assert strict == 1
    assert both == 2, "la seconde passe doit elargir a l'un des mots"


async def test_le_filtre_par_theme(session: AsyncSession) -> None:
    await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()

    _, total = await search_sources(session, theme="justice")

    assert total == 1


async def test_l_etiquetage_thematique_est_deterministe() -> None:
    text = "Un rappel sur la patience et la gratitude envers les bienfaits."

    assert detect_themes(text) == detect_themes(text)
    assert "patience" in detect_themes(text)
    assert "gratitude" in detect_themes(text)
    assert detect_themes("Une phrase sans aucun mot declencheur ici.") == []


async def test_le_corpus_exige_une_session(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{API}/sources")).status_code == 401


async def test_l_api_expose_le_corpus(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    await import_quran(session, arabic=ARABIC, french=FRENCH)
    await session.commit()
    user = await make_user(session, email="c@example.com", account_id="g-c")

    response = await client.get(f"{API}/sources?q=justice", headers=cookies_for(user))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["label"].startswith("Coran 2:1")
    assert body["items"][0]["translations"]["fr"]


async def test_les_themes_sont_annonces(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="th@example.com", account_id="g-th")

    themes = (await client.get(f"{API}/sources/themes", headers=cookies_for(user))).json()

    assert "patience" in themes["themes"]
    assert themes["themes"] == sorted(themes["themes"])
