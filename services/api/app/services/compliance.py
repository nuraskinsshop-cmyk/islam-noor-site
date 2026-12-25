"""Controle de conformite d'un script.

C'est le garde-fou du produit : un script qui echoue ici n'atteint jamais le
rendu. Le controle ne juge pas le fond, il verifie une chose verifiable —
tout texte presente comme une citation provient bien du corpus.
"""

import re
from dataclasses import dataclass

from app.models.enums import SceneRole
from app.models.script import Script

# Guillemets francais, anglais et typographiques.
QUOTE_PATTERN = re.compile(r"[«»\u201c\u201d]|\"[^\"]{12,}\"")
DURATION_TOLERANCE = 0.6  # +/- 60 % de la duree visee


@dataclass(slots=True)
class ComplianceVerdict:
    """Resultat du controle. `notes` explique chaque refus en clair."""

    is_compliant: bool
    violations: list[str]
    warnings: list[str]

    @property
    def notes(self) -> str:
        lines = [f"REFUS: {violation}" for violation in self.violations]
        lines += [f"Avertissement: {warning}" for warning in self.warnings]
        return "\n".join(lines) or "Conforme."


def check_script(
    script: Script, *, target_duration_seconds: int | None = None
) -> ComplianceVerdict:
    """Verifie qu'aucune citation n'echappe au corpus."""
    violations: list[str] = []
    warnings: list[str] = []

    if not script.scenes:
        return ComplianceVerdict(False, ["Le script ne contient aucune scene."], [])

    citation_scenes = [s for s in script.scenes if s.role is SceneRole.CITATION]
    if not citation_scenes:
        violations.append(
            "Aucune scene de citation : une video doit s'appuyer sur au moins une source."
        )

    for scene in script.scenes:
        position = scene.position

        if scene.role is SceneRole.CITATION:
            if not scene.sources:
                violations.append(
                    f"Scene {position} : citation sans source rattachee du corpus."
                )
                continue

            # Le texte dit doit etre celui de la base, au caractere pres.
            expected: set[str] = set()
            for source in scene.sources:
                text = source.text_in(script.language)
                if text:
                    expected.add(text.strip())

            if expected and scene.narration.strip() not in expected:
                violations.append(
                    f"Scene {position} : le texte cite ne correspond pas a celui de la source."
                )

        elif QUOTE_PATTERN.search(scene.narration):
            # Une citation deguisee dans une scene non citationnelle.
            violations.append(
                f"Scene {position} : texte entre guillemets hors d'une scene de citation."
            )

        if not scene.narration.strip():
            violations.append(f"Scene {position} : narration vide.")

        if not scene.visual_intent.strip():
            warnings.append(f"Scene {position} : aucune intention visuelle.")

    if target_duration_seconds:
        duration = script.estimated_duration
        low = target_duration_seconds * (1 - DURATION_TOLERANCE)
        high = target_duration_seconds * (1 + DURATION_TOLERANCE)
        if not low <= duration <= high:
            warnings.append(
                f"Duree estimee {duration:.0f} s, loin des {target_duration_seconds} s vises."
            )

    return ComplianceVerdict(not violations, violations, warnings)
