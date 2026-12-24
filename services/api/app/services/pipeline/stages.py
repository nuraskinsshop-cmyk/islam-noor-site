"""Les trois premieres etapes de la chaine : script, sources, controle.

Les etapes suivantes (voix, visuels, montage, rendu, publication) s'ajoutent
au registre au fur et a mesure qu'elles sont implementees.
"""

from typing import Any

from app.models.enums import JobStage, SceneRole
from app.services.compliance import check_script
from app.services.pipeline.runner import StageContext, StageFailed, stage
from app.services.planner import PlannerUnavailable
from app.services.scripts import ScriptBuildError, generate_script, load_script


@stage(JobStage.SCRIPT)
async def ecrire_le_script(context: StageContext) -> dict[str, Any]:
    """Genere le script, sauf s'il en existe deja un conforme."""
    existing = await load_script(context.session, project_id=context.project.id)
    if existing is not None and existing.is_compliant:
        return {
            "script_id": str(existing.id),
            "scenes": len(existing.scenes),
            "generator": existing.generator,
            "reused": True,
            "detail": f"Script existant repris ({len(existing.scenes)} scenes).",
        }

    try:
        script = await generate_script(context.session, project=context.project)
    except ScriptBuildError as error:
        raise StageFailed(str(error)) from error
    except PlannerUnavailable as error:
        raise StageFailed(f"Le moteur de redaction est indisponible : {error}") from error

    return {
        "script_id": str(script.id),
        "scenes": len(script.scenes),
        "generator": script.generator,
        "reused": False,
        "detail": f"{len(script.scenes)} scenes ecrites par le moteur « {script.generator} ».",
    }


@stage(JobStage.SOURCES)
async def rattacher_les_sources(context: StageContext) -> dict[str, Any]:
    """Verifie que chaque citation pointe vers une source du corpus."""
    script = await load_script(context.session, project_id=context.project.id)
    if script is None:
        raise StageFailed("Aucun script a verifier.")

    references: list[str] = []
    for scene in script.scenes:
        if scene.role is not SceneRole.CITATION:
            continue
        if not scene.sources:
            raise StageFailed(
                f"La scene {scene.position} cite un texte sans source du corpus."
            )
        references += [source.label for source in scene.sources]

    if not references:
        raise StageFailed("Le script ne cite aucune source verifiee.")

    return {
        "references": references,
        "count": len(references),
        "detail": f"{len(references)} source(s) verifiee(s) : {', '.join(references)}.",
    }


@stage(JobStage.CONTROLE)
async def controler_la_conformite(context: StageContext) -> dict[str, Any]:
    """Dernier filtre avant production. Un refus arrete la chaine."""
    script = await load_script(context.session, project_id=context.project.id)
    if script is None:
        raise StageFailed("Aucun script a controler.")

    verdict = check_script(
        script, target_duration_seconds=context.project.target_duration_seconds
    )
    script.is_compliant = verdict.is_compliant
    script.compliance_notes = verdict.notes
    await context.session.flush()

    if not verdict.is_compliant:
        raise StageFailed("Script refuse au controle :\n" + "\n".join(verdict.violations))

    return {
        "warnings": verdict.warnings,
        "estimated_duration": script.estimated_duration,
        "detail": "Script conforme."
        + (f" {len(verdict.warnings)} avertissement(s)." if verdict.warnings else ""),
    }
