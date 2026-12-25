"""Etape de publication.

Elle n'est jamais planifiee par defaut : publier est un acte explicite. Le
mode autonome (etape 9) la demande nommement, et le controle de validation
humaine reste applique dans le service d'envoi.
"""

from typing import Any

from app.models.enums import JobStage, ProjectStatus, SocialPlatform
from app.services import autonomy, publishing
from app.services.pipeline.runner import StageContext, StageFailed, stage
from app.services.scripts import load_script


@stage(JobStage.PUBLICATION)
async def publier(context: StageContext) -> dict[str, Any]:
    """Envoie la video sur la plateforme, une seule fois."""
    platform = SocialPlatform.TIKTOK

    # Seuil de confiance : en dessous, la chaine s'arrete d'elle-meme et rend
    # la main a un humain. C'est un succes de l'etape, pas un echec : elle a
    # fait exactement ce qu'on lui demande.
    script = await load_script(context.session, project_id=context.project.id)
    verdict = autonomy.assess(
        script, target_duration_seconds=context.project.target_duration_seconds
    )
    if not verdict.passes:
        context.project.status = ProjectStatus.A_VALIDER
        await context.session.flush()
        return {
            "published": False,
            "held_for_review": True,
            "reasons": verdict.reasons,
            "detail": "Retenue pour relecture : " + verdict.summary,
        }

    try:
        publication = await publishing.prepare(
            context.session, project=context.project, platform=platform
        )
        if publication.is_sent:
            return {
                "published": True,
                "publication_id": str(publication.id),
                "external_id": publication.external_id,
                "reused": True,
                "detail": "Cette video a déjà été envoyée ; rien n'a été republiée.",
            }

        sent = await publishing.send(
            context.session,
            publication=publication,
            project=context.project,
            user_id=context.project.owner_id,
        )
    except publishing.PublicationRefused as error:
        raise StageFailed(str(error)) from error

    if not sent.is_sent:
        raise StageFailed(sent.last_error or "L'envoi a échoué sans message.")

    return {
        "published": True,
        "publication_id": str(sent.id),
        "external_id": sent.external_id,
        "attempts": sent.attempts,
        "reused": False,
        "detail": f"Envoyée sur {platform} (identifiant {sent.external_id}).",
    }
