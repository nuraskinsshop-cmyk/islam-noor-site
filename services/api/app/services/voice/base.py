"""Contrat commun aux moteurs de voix off.

Une decision de produit est inscrite ici : **le texte arabe des versets n'est
jamais synthetise**. La recitation du Coran obeit a des regles (tajwid) qu'une
voix de synthese ne respecte pas, et une recitation approximative serait une
faute. La voix lit la traduction francaise ; l'arabe reste a l'ecran.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class VoiceUnavailable(Exception):
    """Le moteur de voix ne peut pas fonctionner ici."""


@dataclass(slots=True)
class VoiceClip:
    """Une piste produite pour une scene."""

    path: Path
    duration_seconds: float
    provider: str
    voice: str


class VoiceProvider(Protocol):
    """Tout moteur de voix expose ce contrat."""

    name: str

    @property
    def is_available(self) -> bool: ...

    async def synthesize(
        self, *, text: str, language: str, destination: Path
    ) -> VoiceClip: ...
