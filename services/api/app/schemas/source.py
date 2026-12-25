import uuid

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.enums import SourceGrade, SourceKind


class SourcePublic(BaseModel):
    """Une source telle qu'affichee. La reference est toujours presente."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: SourceKind
    reference: str
    collection: str
    chapter_name: str | None
    text_arabic: str | None
    translations: dict[str, str]
    grade: SourceGrade
    attribution: str | None
    themes: list[str]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def label(self) -> str:
        base = f"{self.collection} {self.reference}"
        return f"{base} ({self.chapter_name})" if self.chapter_name else base


class SourcePage(BaseModel):
    items: list[SourcePublic]
    total: int
    limit: int
    offset: int
