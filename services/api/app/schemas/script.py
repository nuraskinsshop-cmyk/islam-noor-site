import uuid

from pydantic import BaseModel, ConfigDict

from app.models.enums import SceneRole
from app.schemas.source import SourcePublic


class ScenePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    role: SceneRole
    narration: str
    on_screen_text: str | None
    visual_intent: str
    duration_seconds: float
    sources: list[SourcePublic]


class ScriptPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    generator: str
    language: str
    is_compliant: bool
    compliance_notes: str | None
    estimated_duration: float
    scenes: list[ScenePublic]
