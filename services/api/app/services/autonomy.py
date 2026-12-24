"""Mode autonome : de l'idee a la publication, sans intervention.

C'est la promesse du produit, et c'est aussi le point ou une erreur coute le
plus cher. Trois garde-fous l'encadrent :

- **Quota.** Chaque production consomme un credit, decompte avant le depart.
  Les couts d'inference et de rendu sont reels.
- **Seuil de confiance.** Une video ne part toute seule que si le script est
  conforme, sans avertissement, et si chaque citation s'appuie sur une source
  de degre eleve. En dessous, elle s'arrete a « a valider ».
- **Relecture humaine.** Elle reste le reglage par defaut. Le mode autonome
  est un choix explicite du propietaire du projet, projet par projet.
"""

import logging
from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SceneRole, SourceGrade
from app.models.project import Project
from app.models.script import Script
from app.models.user import User
from app.services.compliance import check_script

logger = logging.getLogger(__name__)

# Degres acceptes pour une publication sans relecture. Un hadith faible ne
# part jamais tout seul, meme si le script est par ailleurs conforme.
TRUSTED_GRADES = {SourceGrade.MUTAWATIR, SourceGrade.SAHIH}


class QuotaExhausted(Exception):
    """Le quota mensuel de l'utilisateur est epuise."""


@dataclass(slots=True)
class Confidence:
    """Verdict du seuil d'auto-publication."""

    passes: bool
    reasons: list[str]

    @property
    def summary(self) -> str:
        return "Seuil atteint." if self.passes else " ".join(self.reasons)


def reset_period_if_needed(user: User, today: date | None = None) -> None:
    """Remet le compteur a zero au changement de mois."""
    now = today or date.today()
    if (user.quota_period_start.year, user.quota_period_start.month) != (now.year, now.month):
        user.quota_period_start = now.replace(day=1)
        user.videos_used_this_period = 0


def consume_quota(user: User, today: date | None = None) -> None:
    """Decompte un credit. Leve avant le depart, jamais apres le rendu."""
    reset_period_if_needed(user, today)
    if user.quota_remaining <= 0:
        raise QuotaExhausted(
            f"Quota mensuel épuisé ({user.monthly_video_quota} vidéos). "
            "Il se renouvelle le 1er du mois."
        )
    user.videos_used_this_period += 1


def assess(script: Script | None, *, target_duration_seconds: int | None = None) -> Confidence:
    """Decide si ce script peut etre publie sans relecture humaine."""
    reasons: list[str] = []

    if script is None:
        return Confidence(False, ["Aucun script."])

    verdict = check_script(script, target_duration_seconds=target_duration_seconds)
    if not verdict.is_compliant:
        reasons.append("Le script n'est pas conforme.")
    if verdict.warnings:
        reasons.append(f"{len(verdict.warnings)} avertissement(s) au contrôle.")

    citations = [scene for scene in script.scenes if scene.role is SceneRole.CITATION]
    if not citations:
        reasons.append("Aucune citation.")

    for scene in citations:
        for source in scene.sources:
            if source.grade not in TRUSTED_GRADES:
                reasons.append(
                    f"La scène {scene.position} cite une source de degré "
                    f"« {source.grade} », insuffisant pour une publication automatique."
                )

    return Confidence(not reasons, reasons)


async def start_autonomous(
    session: AsyncSession, *, project: Project, user: User
) -> tuple[Project, bool]:
    """Prepare une production autonome.

    Retourne le projet et si la publication sera tentee. Le seuil de confiance
    n'est evaluable qu'apres l'ecriture du script : ici on decide seulement
    d'inclure l'etape, le service d'envoi refusera si la relecture est requise.
    """
    consume_quota(user)
    will_publish = not project.requires_human_review
    await session.flush()
    logger.info(
        "Production autonome du projet %s ; publication %s",
        project.id,
        "incluse" if will_publish else "exclue (relecture requise)",
    )
    return project, will_publish
