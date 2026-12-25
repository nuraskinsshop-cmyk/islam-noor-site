"""Controle d'integrite du corpus.

Un controle qui ne signale jamais rien ne protege de rien : chaque
anomalie est donc provoquee pour de bon, puis le corpus est remis en
etat.
"""

from typing import Any

import pytest
from sqlalchemy import delete, func, select, update

from app.models.enums import SourceGrade, SourceKind
from app.models.source import Source
from app.services.corpus_integrity import (
    TOTAL_VERSETS,
    VERSETS_PAR_SOURATE,
    squelette,
    verifier,
)


def test_la_somme_canonique_fait_bien_6236() -> None:
    """Le decoupage de reference, verifie pour lui-meme."""
    assert len(VERSETS_PAR_SOURATE) == 114
    assert TOTAL_VERSETS == 6236


def test_les_notations_du_meme_verset_se_rejoignent() -> None:
    """Notation uthmanienne et clavier courant doivent se comparer."""
    uthmani = "بِسۡمِ ٱللَّهِ ٱلرَّحۡمَـٰنِ ٱلرَّحِیمِ"
    clavier = "بسم الله الرحمن الرحيم"

    assert squelette(uthmani) == squelette(clavier)


def test_deux_versets_differents_ne_se_confondent_pas() -> None:
    """La normalisation ne doit pas tout aplatir non plus."""
    assert squelette("قل هو الله أحد") != squelette("والعصر")


async def _corpus_minimal(session: Any) -> None:
    """Deux sourates completes : la 103 (3 versets) et la 112 (4)."""
    await session.execute(delete(Source))
    textes = {
        (103, 1): ("وَٱلۡعَصۡرِ", "Par le temps"),
        (103, 2): ("إِنَّ ٱلۡإِنسَـٰنَ لَفِی خُسۡرٍ", "L'homme est en perdition"),
        (103, 3): ("إِلَّا ٱلَّذِینَ ءَامَنُوا۟", "Sauf ceux qui croient"),
        (112, 1): ("قُلۡ هُوَ ٱللَّهُ أَحَدٌ", "Dis : Il est Allah, Unique"),
        (112, 2): ("ٱللَّهُ ٱلصَّمَدُ", "Allah, le Seul à être imploré"),
        (112, 3): ("لَمۡ یَلِدۡ وَلَمۡ یُولَدۡ", "Il n'a jamais engendré"),
        (112, 4): ("وَلَمۡ یَكُن لَّهُۥ كُفُوًا أَحَدُۢ", "Nul n'est égal à Lui"),
    }
    for (sourate, verset), (arabe, francais) in textes.items():
        session.add(
            Source(
                kind=SourceKind.VERSET,
                reference=f"{sourate}:{verset}",
                collection="Coran",
                chapter_number=sourate,
                verse_number=verset,
                text_arabic=arabe,
                translations={"fr": francais},
                grade=SourceGrade.MUTAWATIR,
                search_fr=None,
                themes=[],
            )
        )
    await _indexer(session)


async def _indexer(session: Any) -> None:
    """Pose l'index plein texte, comme le fait l'import en production."""
    await session.execute(
        update(Source).values(
            search_fr=func.to_tsvector("french", Source.translations["fr"].astext)
        )
    )
    await session.flush()


async def test_un_corpus_vide_est_signale(session: Any) -> None:
    """Le cas qui, sans garde, ferait passer tous les autres controles."""
    await session.execute(delete(Source))
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any("Aucune sourate" in a for a in rapport.anomalies)


async def test_un_verset_manquant_est_signale(session: Any) -> None:
    """Le defaut qui, en production, ne se verrait pas a l'usage."""
    await _corpus_minimal(session)
    await session.execute(
        delete(Source).where(Source.chapter_number == 112, Source.verse_number == 3)
    )
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any(
        "Sourate 112" in a and "3 versets" in a for a in rapport.anomalies
    ), rapport.anomalies


async def test_une_numerotation_trouee_est_signalee(session: Any) -> None:
    """Le bon nombre de versets ne prouve pas qu'ils se suivent."""
    await _corpus_minimal(session)
    # On remplace le verset 2 par un doublon du 4 : le compte reste bon.
    await session.execute(
        update(Source)
        .where(Source.chapter_number == 112, Source.verse_number == 2)
        .values(verse_number=5, reference="112:5")
    )
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any("trouee" in a for a in rapport.anomalies), rapport.anomalies


async def test_un_doublon_est_signale(session: Any) -> None:
    await _corpus_minimal(session)
    await session.execute(
        update(Source)
        .where(Source.chapter_number == 112, Source.verse_number == 2)
        .values(verse_number=1)
    )
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any("double" in a for a in rapport.anomalies), rapport.anomalies


async def test_un_verset_temoin_altere_est_signale(session: Any) -> None:
    """Le compte peut etre juste et le texte faux : c'est le pire cas."""
    await _corpus_minimal(session)
    await session.execute(
        update(Source)
        .where(Source.reference == "112:1")
        .values(text_arabic="وَٱلۡعَصۡرِ")  # le bon nombre, le mauvais verset
    )
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any("112:1" in a for a in rapport.anomalies), rapport.anomalies


async def test_un_texte_arabe_vide_est_signale(session: Any) -> None:
    await _corpus_minimal(session)
    await session.execute(
        update(Source).where(Source.reference == "103:2").values(text_arabic="")
    )
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any("sans texte arabe" in a for a in rapport.anomalies), rapport.anomalies


async def test_un_grade_errone_est_signale(session: Any) -> None:
    """Un verset du Coran est mutawatir ; l'inverse trahit un import fautif."""
    await _corpus_minimal(session)
    await session.execute(
        update(Source).where(Source.reference == "103:1").values(grade=SourceGrade.DAIF)
    )
    await session.flush()

    rapport = await verifier(session)

    assert not rapport.intact
    assert any("mutawatir" in a for a in rapport.anomalies), rapport.anomalies


async def test_le_rapport_nomme_ce_qui_cloche(session: Any) -> None:
    """Le resume doit etre lisible par l'operateur, pas seulement vrai."""
    await session.execute(delete(Source))
    await session.flush()

    rapport = await verifier(session)

    assert "incomplet" in rapport.resume().lower()
    assert "Aucune sourate" in rapport.resume()


@pytest.mark.parametrize("sourate,attendu", [(1, 7), (2, 286), (112, 4), (114, 6)])
def test_quelques_comptes_connus(sourate: int, attendu: int) -> None:
    """Garde-fou contre une faute de frappe dans la table de reference."""
    assert VERSETS_PAR_SOURATE[sourate - 1] == attendu


async def test_un_corpus_sain_ne_declenche_rien(session: Any) -> None:
    """Sans ce test, tous les autres passeraient avec un controle
    qui refuse systematiquement."""
    await _corpus_minimal(session)
    # Le corpus minimal n'a que deux sourates : on verifie donc les
    # controles par sourate, pas le total.
    rapport = await verifier(session)

    # Les temoins des autres sourates manquent legitimement ici ; on
    # ne retient que ce qui concerne les deux sourates presentes.
    propres = [
        a
        for a in rapport.anomalies
        if a.startswith("Sourate") or "103:" in a or "112:" in a
    ]
    assert propres == [], propres
    assert (
        rapport.sourates == 2
    ), "les deux sourates completes doivent etre reconnues"


async def test_un_corpus_complet_est_declare_intact(session: Any) -> None:
    """Le vrai cas nominal : 6236 versets, aucune anomalie."""
    await session.execute(delete(Source))
    for numero, compte in enumerate(VERSETS_PAR_SOURATE, start=1):
        for verset in range(1, compte + 1):
            reference = f"{numero}:{verset}"
            session.add(
                Source(
                    kind=SourceKind.VERSET,
                    reference=reference,
                    collection="Coran",
                    chapter_number=numero,
                    verse_number=verset,
                    text_arabic="قُلۡ هُوَ ٱللَّهُ أَحَدٌ",
                    translations={"fr": "texte"},
                    grade=SourceGrade.MUTAWATIR,
                    themes=[],
                )
            )
    await session.flush()
    # Les temoins doivent porter leur vrai texte.
    temoins = {
        "1:1": "بِسۡمِ ٱللَّهِ ٱلرَّحۡمَـٰنِ ٱلرَّحِیمِ",
        "2:255": "ٱللَّهُ لَاۤ إِلَـٰهَ إِلَّا هُوَ ٱلۡحَیُّ ٱلۡقَیُّومُ",
        "103:1": "وَٱلۡعَصۡرِ",
        "112:4": "وَلَمۡ یَكُن لَّهُۥ كُفُوًا أَحَدُۢ",
    }
    for reference, texte in temoins.items():
        await session.execute(
            update(Source).where(Source.reference == reference).values(text_arabic=texte)
        )
    await _indexer(session)

    rapport = await verifier(session)

    assert rapport.intact, rapport.anomalies
    assert rapport.total == TOTAL_VERSETS
    assert rapport.sourates == 114
    assert "intact" in rapport.resume()

    # Et le corpus est bien celui qu'on croit.
    compte_reel = await session.scalar(
        select(Source.chapter_number).where(Source.reference == "2:286")
    )
    assert compte_reel == 2
