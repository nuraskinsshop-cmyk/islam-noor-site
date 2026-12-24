"""Composition visuelle : ce que l'on montre, et ce que l'on refuse de montrer.

Deux contraintes de fond, inscrites dans le code et non dans une consigne :

1. **Aucune figuration.** Pas de visage, pas de silhouette, pas de
   representation d'un prophete. Le systeme visuel est abstrait : degrades,
   geometrie, typographie. Les fonds sont *generes*, donc sans question de
   licence ni de provenance.
2. **Rejouable.** La video se decrit entierement par une timeline JSON. Deux
   rendus du meme projet donnent le meme resultat, et un montage peut etre
   relu, verifie ou corrige sans relancer l'ecriture.
"""

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.models.enums import SceneRole

# Mots qui decrivent une figure humaine ou une representation prohibee. Toute
# intention visuelle qui en contient une est refusee, quelle que soit sa source.
FIGURATION_PATTERN = re.compile(
    r"\b("
    r"visage|visages|portrait|portraits|personnage|personnages|silhouette|"
    r"silhouettes|homme|femme|enfant|humain|humaine|humains|prophete|prophète|"
    r"messager|compagnon|ange|anges|statue|idole|acteur|actrice|mannequin|"
    r"face|person|people|human|angel"
    r")\b",
    re.IGNORECASE,
)


class VisualRejected(Exception):
    """L'intention visuelle enfreint une contrainte du produit."""


def check_visual_intent(intent: str) -> None:
    """Refuse une intention visuelle qui demande une figuration."""
    found = FIGURATION_PATTERN.search(intent)
    if found:
        raise VisualRejected(
            f"L'intention visuelle evoque une figuration interdite : « {found.group(0)} ». "
            "Les visuels de ce produit sont abstraits."
        )


# Palettes par role : une video reste lisible parce que ses fonds se
# ressemblent. Couleurs en hexadecimal, du plus sombre au plus clair.
PALETTES: dict[SceneRole, tuple[str, str]] = {
    SceneRole.ACCROCHE: ("0d1f1b", "1d4b3f"),
    SceneRole.CONTEXTE: ("10211f", "22544a"),
    SceneRole.CITATION: ("07120f", "123028"),
    SceneRole.EXPLICATION: ("121f1c", "265a4c"),
    SceneRole.CONCLUSION: ("0d1f1b", "1a4238"),
}
DEFAULT_PALETTE = ("0d1f1b", "1d4b3f")


@dataclass(slots=True)
class TimelineScene:
    """Une scene, telle que le moteur de rendu la recevra."""

    position: int
    role: str
    start: float
    duration: float
    background: dict[str, Any]
    on_screen_text: str | None
    source_label: str | None


@dataclass(slots=True)
class Timeline:
    """La description complete de la video. Suffit a la refabriquer."""

    version: int
    width: int
    height: int
    fps: int
    total_duration: float
    audio_path: str
    subtitles_path: str
    scenes: list[TimelineScene] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            **{k: v for k, v in asdict(self).items() if k != "scenes"},
            "scenes": [asdict(scene) for scene in self.scenes],
        }


def background_for(role: SceneRole, position: int) -> dict[str, Any]:
    """Fond genere : un degrade oriente, decale scene apres scene.

    Le fond est calcule, jamais telecharge : rien a crediter, rien a verifier.
    """
    start, end = PALETTES.get(role, DEFAULT_PALETTE)
    return {
        "type": "degrade",
        "color_start": start,
        "color_end": end,
        # L'angle tourne lentement : les scenes se distinguent sans rompre l'unite.
        "angle": (position * 37) % 360,
        "speed": 0.05,
    }
