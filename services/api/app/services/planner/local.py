"""Planificateur local, sans appel reseau.

Il ne remplace pas un modele de langage pour la qualite d'ecriture : il
assemble une structure narrative correcte a partir de formulations fixes et
de la source choisie. Son interet est d'etre deterministe, gratuit et
toujours disponible — la chaine complete tourne sans aucune cle d'API.
"""

import re

from app.models.enums import SceneRole
from app.services.planner.base import (
    PlannedScene,
    PlannedScript,
    SourceCandidate,
)

NAME = "local"

_THEME_PHRASES: dict[str, tuple[str, str]] = {
    "patience": ("l'endurance face à l'épreuve", "ce que la patience change"),
    "gratitude": ("la reconnaissance des bienfaits", "pourquoi remercier change le regard"),
    "priere": ("la place de la prière", "ce que la prière ancre au quotidien"),
    "charite": ("le partage avec les autres", "ce que donner produit"),
    "repentir": ("le retour après la faute", "la porte qui reste ouverte"),
    "confiance": ("la confiance placée en Allah", "ce que la confiance apaise"),
    "epreuve": ("le sens de l'épreuve", "ce que traverse celui qui endure"),
    "justice": ("l'équité entre les gens", "ce que la justice protège"),
    "savoir": ("la valeur du savoir", "ce que la réflexion ouvre"),
    "humilite": ("l'humilité devant Allah", "ce que l'orgueil coûte"),
}

_DEFAULT_PHRASES = ("ce rappel", "ce qu'il change dans une journée")


# Debuts de phrase qui formulent une consigne : « Explique la patience » doit
# devenir « la patience », sinon l'accroche reprend le verbe de l'utilisateur.
_LEADING_INSTRUCTION = re.compile(
    r"^(?:peux-tu\s+|j'?aimerais\s+|je\s+veux\s+)?"
    r"(?:explique[rz]?|parle[rz]?|raconte[rz]?|montre[rz]?|fais|fai[rs]e|"
    r"donne[rz]?|presente[rz]?|cree[rz]?)\b[\s,:-]*(?:moi|nous)?[\s,:-]*"
    r"(?:une?\s+video\s+sur\s+|un\s+rappel\s+sur\s+|sur\s+)?",
    re.IGNORECASE,
)


def _clean(idea: str) -> str:
    """Normalise l'idee pour l'inserer dans une phrase, sans le verbe de consigne."""
    text = re.sub(r"\s+", " ", idea).strip().rstrip(".!?")
    text = _LEADING_INSTRUCTION.sub("", text).strip()
    if not text:
        text = re.sub(r"\s+", " ", idea).strip().rstrip(".!?")
    return text[0].lower() + text[1:] if text else text


def _phrases(candidate: SourceCandidate | None) -> tuple[str, str]:
    for theme in candidate.themes if candidate else []:
        if theme in _THEME_PHRASES:
            return _THEME_PHRASES[theme]
    return _DEFAULT_PHRASES


class LocalPlanner:
    """Structure en cinq temps : accroche, contexte, citation, explication, conclusion."""

    name = NAME

    @property
    def is_available(self) -> bool:
        return True

    async def plan(
        self,
        *,
        idea: str,
        language: str,
        target_duration_seconds: int,
        tone: str | None,
        candidates: list[SourceCandidate],
    ) -> PlannedScript:
        subject = _clean(idea)
        chosen = candidates[0] if candidates else None
        angle, payoff = _phrases(chosen)

        scenes = [
            PlannedScene(
                role=SceneRole.ACCROCHE,
                narration=f"Une question simple : {subject} ?",
                visual_intent="fond sobre, texte centré, entrée lente",
            ),
            PlannedScene(
                role=SceneRole.CONTEXTE,
                narration=(
                    f"Avant de répondre, posons {angle}. "
                    "Le Coran en parle avec des mots précis."
                ),
                visual_intent="dégradé calme, texte en bas",
            ),
        ]

        if chosen is not None:
            scenes.append(
                PlannedScene(
                    role=SceneRole.CITATION,
                    # Volontairement vide : le texte est recopie depuis la base.
                    narration="",
                    visual_intent="fond foncé, citation centrée, référence visible",
                    source_id=chosen.id,
                )
            )

        scenes.append(
            PlannedScene(
                role=SceneRole.EXPLICATION,
                narration=(
                    f"Ce passage dit {payoff}. "
                    "Il ne promet pas la facilité, il indique une direction."
                ),
                visual_intent="fond clair, texte progressif",
            )
        )
        scenes.append(
            PlannedScene(
                role=SceneRole.CONCLUSION,
                narration="Gardez cette référence, et revenez-y quand le besoin se présente.",
                visual_intent="fond sobre, référence rappelée en bas",
            )
        )

        return PlannedScript(generator=self.name, language=language, scenes=scenes)
