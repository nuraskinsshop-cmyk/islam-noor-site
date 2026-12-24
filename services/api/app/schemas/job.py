import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import JobStage, JobStatus


class JobStepPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stage: JobStage
    position: int
    status: JobStatus
    detail: str | None
    error: str | None
    duration_seconds: float | None


class JobPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    status: JobStatus
    current_stage: JobStage | None
    error: str | None
    attempt: int
    progress: float
    is_finished: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    steps: list[JobStepPublic]
