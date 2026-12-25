"""Planificateur adosse a l'API Claude.

Le modele recoit l'idee et une liste de sources candidates, et renvoie une
structure. Il choisit une source par son identifiant ; il ne reproduit jamais
le texte d'une citation, qui serait alors invérifiable.
"""

import json
import uuid
from typing import Any

import httpx

from app.core.config import get_settings
from app.models.enums import SceneRole
from app.services.planner.base import (
    PlannedScene,
    PlannedScript,
    PlannerUnavailable,
    SourceCandidate,
)

settings = get_settings()
NAME = "anthropic"
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"

SYSTEM_PROMPT = """\
Tu es realisateur de videos courtes en francais, sur du contenu educatif islamique.

Regles absolues :
- Tu ne reproduis JAMAIS le texte d'un verset ou d'un hadith. Pour une scene de
  citation, tu renvoies uniquement le `source_id` choisi dans la liste fournie,
  et tu laisses `narration` vide. Le texte exact sera insere depuis la base.
- Tu n'inventes aucune reference et tu n'utilises que les source_id fournis.
- Tu n'ecris pas de texte entre guillemets dans les autres scenes.
- Pas de description de personnage ni de figure humaine dans `visual_intent`.

Tu produis une structure en 4 a 6 scenes : une accroche, un contexte, au moins
une citation, une explication, une conclusion."""

SCENE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "minItems": 4,
            "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {
                    "role": {
                        "type": "string",
                        "enum": [role.value for role in SceneRole],
                    },
                    "narration": {"type": "string"},
                    "visual_intent": {"type": "string"},
                    "source_id": {"type": ["string", "null"]},
                },
                "required": ["role", "narration", "visual_intent"],
            },
        }
    },
    "required": ["scenes"],
}


class AnthropicPlanner:
    """Appelle l'API Claude en sortie structuree."""

    name = NAME

    @property
    def is_available(self) -> bool:
        return bool(settings.llm_api_key)

    async def plan(
        self,
        *,
        idea: str,
        language: str,
        target_duration_seconds: int,
        tone: str | None,
        candidates: list[SourceCandidate],
    ) -> PlannedScript:
        if not self.is_available:
            raise PlannerUnavailable("Aucune cle d'API n'est configuree pour le modele.")

        payload = {
            "model": settings.llm_model,
            "max_tokens": 2000,
            "system": SYSTEM_PROMPT,
            "tools": [
                {
                    "name": "proposer_script",
                    "description": "Propose la structure de la video.",
                    "input_schema": SCENE_SCHEMA,
                }
            ],
            "tool_choice": {"type": "tool", "name": "proposer_script"},
            "messages": [
                {
                    "role": "user",
                    "content": self._prompt(idea, target_duration_seconds, tone, candidates),
                }
            ],
        }

        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    API_URL,
                    json=payload,
                    headers={
                        "x-api-key": settings.llm_api_key,
                        "anthropic-version": API_VERSION,
                        "content-type": "application/json",
                    },
                )
        except httpx.HTTPError as error:
            raise PlannerUnavailable(f"Modele injoignable : {error}") from error

        if response.status_code != httpx.codes.OK:
            raise PlannerUnavailable(
                f"Le modele a repondu {response.status_code}: {response.text[:200]}"
            )

        return self._parse(response.json(), language, candidates)

    def _prompt(
        self,
        idea: str,
        duration: int,
        tone: str | None,
        candidates: list[SourceCandidate],
    ) -> str:
        listing = "\n".join(
            f"- source_id={candidate.id} | {candidate.label} | {candidate.text[:220]}"
            for candidate in candidates
        )
        return (
            f"Idee : {idea}\n"
            f"Duree visee : {duration} secondes\n"
            f"Ton : {tone or 'pedagogique et sobre'}\n\n"
            f"Sources disponibles (choisis-en une par scene de citation) :\n{listing}\n\n"
            "Appelle l'outil proposer_script."
        )

    def _parse(
        self, body: dict[str, Any], language: str, candidates: list[SourceCandidate]
    ) -> PlannedScript:
        tool_input: dict[str, Any] | None = None
        for block in body.get("content", []):
            if isinstance(block, dict) and block.get("type") == "tool_use":
                tool_input = block.get("input")
                break

        if not isinstance(tool_input, dict):
            raise PlannerUnavailable("Le modele n'a pas renvoye de structure exploitable.")

        allowed = {candidate.id for candidate in candidates}
        scenes: list[PlannedScene] = []

        for raw in tool_input.get("scenes", []):
            if not isinstance(raw, dict):
                continue
            try:
                role = SceneRole(raw["role"])
            except (KeyError, ValueError):
                continue

            source_id = self._source_id(raw.get("source_id"), allowed)
            # Une scene de citation sans source valide est ecartee : mieux vaut
            # une video plus courte qu'une citation non verifiable.
            if role is SceneRole.CITATION and source_id is None:
                continue

            scenes.append(
                PlannedScene(
                    role=role,
                    narration="" if role is SceneRole.CITATION else str(raw.get("narration", "")),
                    visual_intent=str(raw.get("visual_intent") or "fond sobre"),
                    source_id=source_id,
                )
            )

        if not scenes:
            raise PlannerUnavailable("Le modele n'a propose aucune scene exploitable.")

        return PlannedScript(generator=self.name, language=language, scenes=scenes)

    @staticmethod
    def _source_id(value: Any, allowed: set[uuid.UUID]) -> uuid.UUID | None:
        if not value:
            return None
        try:
            parsed = uuid.UUID(str(value))
        except ValueError:
            return None
        # Le modele ne peut pas inventer un identifiant : il doit venir de la liste.
        return parsed if parsed in allowed else None


def debug_payload(body: dict[str, Any]) -> str:
    """Trace lisible d'une reponse brute, pour les journaux d'erreur."""
    return json.dumps(body, ensure_ascii=False)[:500]
