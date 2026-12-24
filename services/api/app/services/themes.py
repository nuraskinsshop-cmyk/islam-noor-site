"""Lexique thematique du corpus.

L'etiquetage thematique est une aide a la recherche, pas une interpretation :
il associe des mots-cles francais a un theme, de maniere transparente et
verifiable. Il ne modifie jamais le texte d'une source.
"""

from typing import Final

# theme -> mots declencheurs (compares sur la traduction francaise, sans accents)
THEME_LEXICON: Final[dict[str, tuple[str, ...]]] = {
    "patience": ("patien", "endur", "perseve", "constan"),
    "gratitude": ("remerci", "reconnaiss", "gratitude", "bienfait", "graces"),
    "priere": ("priere", "salat", "invoqu", "prosterne", "adorer", "adoration"),
    "charite": ("aumone", "depense", "donner aux", "pauvre", "necessiteux", "orphelin"),
    "repentir": ("repent", "pardon", "revenir a allah", "absou", "efface"),
    "confiance": ("confianc", "repose-toi", "suffit a", "protecteur", "garant"),
    "crainte": ("crain", "pieux", "piete", "redout"),
    "esperance": ("espoir", "esper", "misericord", "clement"),
    "famille": ("parents", "pere et mere", "epoux", "epouse", "enfants", "proches"),
    "savoir": ("savoir", "science", "connaiss", "meditent", "reflechiss", "raison"),
    "justice": ("justice", "equite", "injust", "balance", "temoign"),
    "humilite": ("humil", "orgueil", "arrogan", "vanite", "modest"),
    "verite": ("verite", "mensonge", "sincer", "hypocri"),
    "epreuve": ("eprouv", "epreuve", "malheur", "difficult", "affliction"),
    "mort": ("mort", "trepas", "ame revient", "terme fixe"),
    "au_dela": ("paradis", "jardin", "enfer", "resurrection", "jour dernier", "au-dela"),
    "unicite": ("nul autre dieu", "unique", "associe", "seigneur des mondes"),
    "bonte": ("bienfais", "bonte", "douceur", "genereu", "bien aux gens"),
}

_ACCENTS = str.maketrans(
    "àâäáãåçéèêëíìîïñóòôöõúùûüýÿÀÂÄÁÃÅÇÉÈÊËÍÌÎÏÑÓÒÔÖÕÚÙÛÜÝ",
    "aaaaaaceeeeiiiinooooouuuuyyAAAAAACEEEEIIIINOOOOOUUUUY",
)


def normalise(text: str) -> str:
    """Minuscules sans accents : la comparaison ne doit pas dependre de la saisie."""
    return text.translate(_ACCENTS).lower()


def detect_themes(french_text: str) -> list[str]:
    """Themes declenches par un texte. Deterministe, donc reproductible."""
    haystack = normalise(french_text)
    return sorted(
        theme
        for theme, keywords in THEME_LEXICON.items()
        if any(keyword in haystack for keyword in keywords)
    )


def known_themes() -> list[str]:
    return sorted(THEME_LEXICON)
