"""Contrat commun aux planificateurs de script.

Un planificateur propose une structure : des scenes, leur role, leur texte,
et pour une scene de citation **l'identifiant d'une source du corpus**. Il ne
redige jamais le texte d'une citation : celui-ci est recopie depuis la base
par le constructeur de script (app.services.scripts).
"""

import uuid
from dataclasses import dataclass, field
from typing import Protocol

from app.models.enums import SceneRole

# Debit de lecture d'une voix off francaise, en caracteres par seconde.
# Mesure usuelle pour une diction posee, adaptee au format court.
CHARS_PER_SECOND = 14.0
MIN_SCENE_SECONDS = 1.8
MAX_SCENE_SECONDS = 20.0


def estimate_duration(text: str) -> float:
    """Duree de lecture estimee d'un texte, bornee pour rester exploitable."""
    raw = len(text.strip()) / CHARS_PER_SECOND
    return round(min(max(raw, MIN_SCENE_SECONDS), MAX_SCENE_SECONDS), 2)


@dataclass(slots=True)
class PlannedScene:
    """Une scene proposee par un planificateur."""

    role: SceneRole
    narration: str
    visual_intent: str
    # Renseigne uniquement pour une scene de citation : le texte viendra de la base.
    source_id: uuid.UUID | None = None

    @property
    def duration_seconds(self) -> float:
        return estimate_duration(self.narration)


@dataclass(slots=True)
class PlannedScript:
    """Le plan complet, avant ecriture en base et avant controle de conformite."""

    generator: str
    language: str
    scenes: list[PlannedScene] = field(default_factory=list)

    @property
    def estimated_duration(self) -> float:
        return round(sum(scene.duration_seconds for scene in self.scenes), 2)


@dataclass(slots=True)
class SourceCandidate:
    """Une source proposee au planificateur. Il choisit, il ne redige pas."""

    id: uuid.UUID
    label: str
    text: str
    themes: list[str]


class PlannerUnavailable(Exception):
    """Le planificateur ne peut pas fonctionner (cle absente, service injoignable)."""


class ScriptPlanner(Protocol):
    """Tout planificateur expose ce contrat, quel que soit le moteur derriere."""

    name: str

    @property
    def is_available(self) -> bool:
        """Faux si le moteur ne peut pas tourner ici : on bascule sur un autre."""
        ...

    async def plan(
        self,
        *,
        idea: str,
        language: str,
        target_duration_seconds: int,
        tone: str | None,
        candidates: list[SourceCandidate],
    ) -> PlannedScript: ...
