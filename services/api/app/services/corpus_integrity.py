"""Controle d'integrite du corpus coranique.

Un corpus incomplet ne se voit pas a l'usage : la recherche renvoie
simplement moins de resultats, et une video peut etre produite sans
jamais citer le verset manquant. Le defaut passerait donc inapercu
jusqu'au jour ou quelqu'un le remarque dans une video publiee.

Ce module compare la base au decoupage canonique du Coran. Il ne
depend d'aucun service exterieur : la structure du texte est fixe et
connue, elle n'a pas a etre redemandee a une API pour etre verifiee.
"""

import unicodedata
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SourceGrade, SourceKind
from app.models.source import Source

# Nombre de versets de chaque sourate, dans l'ordre du mushaf.
# Somme : 6236.
VERSETS_PAR_SOURATE: tuple[int, ...] = (
    7, 286, 200, 176, 120, 165, 206, 75, 129, 109,
    123, 111, 43, 52, 99, 128, 111, 110, 98, 135,
    112, 78, 118, 64, 77, 227, 93, 88, 69, 60,
    34, 30, 73, 54, 45, 83, 182, 88, 75, 85,
    54, 53, 89, 59, 37, 35, 38, 29, 18, 45,
    60, 49, 62, 55, 78, 96, 29, 22, 24, 13,
    14, 11, 11, 18, 12, 12, 30, 52, 52, 44,
    28, 28, 20, 56, 40, 31, 50, 40, 46, 42,
    29, 19, 36, 25, 22, 17, 19, 26, 30, 20,
    15, 21, 11, 8, 8, 19, 5, 8, 8, 11,
    11, 8, 3, 9, 5, 4, 7, 3, 6, 3,
    5, 4, 5, 6,
)

TOTAL_VERSETS = sum(VERSETS_PAR_SOURATE)

# Versets temoins, dans leur orthographe usuelle. La comparaison se
# fait sur le squelette consonantique, voir `squelette()`.
TEMOINS: dict[str, str] = {
    "1:1": "بسم الله الرحمن الرحيم",
    "2:255": "الله لا إله إلا هو الحي القيوم",
    "103:1": "والعصر",
    "112:1": "قل هو الله أحد",
    "112:4": "ولم يكن له كفوا أحد",
}

# Allongement typographique, sans valeur phonetique.
TATWEEL = "\u0640"

# Lettres que la notation uthmanienne ecrit autrement sans changer le
# texte lu : alif wasla, alif a hamza, yeh farsi, alif maqsura.
EQUIVALENCES = str.maketrans(
    {
        "\u0671": "\u0627",
        "\u0622": "\u0627",
        "\u0623": "\u0627",
        "\u0625": "\u0627",
        "\u06cc": "\u064a",
        "\u0649": "\u064a",
        "\u0629": "\u0647",
    }
)


def squelette(texte: str) -> str:
    """Reduit un texte arabe a ses consonnes, pour pouvoir le comparer.

    Le corpus suit la notation uthmanienne : vocalisation complete,
    petites lettres superscrites, alif wasla. Un meme verset s'y ecrit
    donc differemment de sa transcription au clavier, sans que le texte
    lu differe d'une lettre. Comparer les chaines brutes signalerait des
    ecarts qui n'existent pas.
    """
    nu = "".join(
        c
        for c in unicodedata.normalize("NFD", texte)
        # Mn : vocalisation. Lm : petites lettres superscrites.
        if unicodedata.category(c) not in {"Mn", "Lm"} and c != TATWEEL
    )
    return nu.translate(EQUIVALENCES).replace(" ", "")


@dataclass
class Rapport:
    """Resultat du controle. `intact` dit si le corpus est utilisable."""

    total: int = 0
    sourates: int = 0
    anomalies: list[str] = field(default_factory=list)

    @property
    def intact(self) -> bool:
        return not self.anomalies

    def resume(self) -> str:
        if self.intact:
            return (
                f"Corpus intact : {self.total} versets, "
                f"{self.sourates} sourates, comptes canoniques respectes."
            )
        lignes = "\n".join(f"  - {a}" for a in self.anomalies)
        return f"Corpus incomplet ou altere ({len(self.anomalies)}) :\n{lignes}"


async def verifier(session: AsyncSession) -> Rapport:
    """Compare le corpus en base au decoupage canonique du Coran."""
    rapport = Rapport()
    versets = select(Source).where(Source.kind == SourceKind.VERSET)

    rapport.total = (
        await session.scalar(select(func.count()).select_from(versets.subquery())) or 0
    )
    if rapport.total != TOTAL_VERSETS:
        rapport.anomalies.append(
            f"{rapport.total} versets en base, {TOTAL_VERSETS} attendus."
        )

    comptes = (
        await session.execute(
            select(
                Source.chapter_number,
                func.count(),
                func.max(Source.verse_number),
                func.count(func.distinct(Source.verse_number)),
            )
            .where(Source.kind == SourceKind.VERSET)
            .group_by(Source.chapter_number)
            .order_by(Source.chapter_number)
        )
    ).all()
    rapport.sourates = len(comptes)

    # Sans cette garde, un corpus vide ferait passer toutes les boucles
    # qui suivent, faute de ligne a examiner.
    if not comptes:
        rapport.anomalies.append("Aucune sourate en base.")
        return rapport
    if rapport.sourates != len(VERSETS_PAR_SOURATE):
        rapport.anomalies.append(
            f"{rapport.sourates} sourates, {len(VERSETS_PAR_SOURATE)} attendues."
        )

    for numero, presents, dernier, distincts in comptes:
        if numero is None or not 1 <= numero <= len(VERSETS_PAR_SOURATE):
            rapport.anomalies.append(f"Numero de sourate hors bornes : {numero}.")
            continue
        attendu = VERSETS_PAR_SOURATE[numero - 1]
        if presents != attendu:
            rapport.anomalies.append(
                f"Sourate {numero} : {presents} versets, {attendu} attendus."
            )
        if distincts != presents:
            rapport.anomalies.append(
                f"Sourate {numero} : {presents - distincts} verset(s) en double."
            )
        elif dernier != presents:
            rapport.anomalies.append(
                f"Sourate {numero} : numerotation trouee "
                f"(dernier verset {dernier}, {presents} presents)."
            )

    sans_arabe = await session.scalar(
        select(func.count())
        .select_from(Source)
        .where(
            Source.kind == SourceKind.VERSET,
            (Source.text_arabic.is_(None)) | (func.length(Source.text_arabic) == 0),
        )
    )
    if sans_arabe:
        rapport.anomalies.append(f"{sans_arabe} verset(s) sans texte arabe.")

    sans_index = await session.scalar(
        select(func.count())
        .select_from(Source)
        .where(Source.kind == SourceKind.VERSET, Source.search_fr.is_(None))
    )
    if sans_index:
        rapport.anomalies.append(
            f"{sans_index} verset(s) absents de l'index de recherche."
        )

    mal_notes = await session.scalar(
        select(func.count())
        .select_from(Source)
        .where(Source.kind == SourceKind.VERSET, Source.grade != SourceGrade.MUTAWATIR)
    )
    if mal_notes:
        rapport.anomalies.append(
            f"{mal_notes} verset(s) non notes mutawatir ; "
            "un verset du Coran l'est toujours."
        )

    # Temoins : le compte peut etre juste et le texte faux.
    for reference, texte_attendu in TEMOINS.items():
        texte = await session.scalar(
            select(Source.text_arabic).where(
                Source.kind == SourceKind.VERSET, Source.reference == reference
            )
        )
        if texte is None:
            rapport.anomalies.append(f"Verset temoin {reference} absent.")
        elif not squelette(texte).startswith(squelette(texte_attendu)):
            rapport.anomalies.append(
                f"Verset temoin {reference} : le texte ne correspond pas."
            )

    return rapport
