import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr

from app.models.enums import UserRole


class UserPublic(BaseModel):
    """Profil renvoye au frontend. N'expose ni jeton, ni identifiant de fournisseur."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    display_name: str
    avatar_url: str | None
    role: UserRole
    monthly_video_quota: int
    videos_used_this_period: int
    quota_remaining: int
    created_at: datetime
