"""Choix du planificateur de script.

On prefere le modele de langage quand une cle est configuree, et on retombe
sur le moteur local sinon. Le reste de l'application ne sait pas lequel tourne :
seul le champ `generator` du script garde la trace de ce qui a produit quoi.
"""

from app.services.planner.anthropic import AnthropicPlanner
from app.services.planner.base import (
    PlannedScene,
    PlannedScript,
    PlannerUnavailable,
    ScriptPlanner,
    SourceCandidate,
    estimate_duration,
)
from app.services.planner.local import LocalPlanner

__all__ = [
    "AnthropicPlanner",
    "LocalPlanner",
    "PlannedScene",
    "PlannedScript",
    "PlannerUnavailable",
    "ScriptPlanner",
    "SourceCandidate",
    "available_planners",
    "estimate_duration",
    "get_planner",
]


def get_planner() -> ScriptPlanner:
    for planner in (AnthropicPlanner(), LocalPlanner()):
        if planner.is_available:
            return planner
    return LocalPlanner()


def available_planners() -> list[str]:
    return [p.name for p in (AnthropicPlanner(), LocalPlanner()) if p.is_available]
