import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import SocialPlatform
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.user import User


class SocialAccount(UUIDMixin, TimestampMixin, Base):
    """Compte de publication connecte (TikTok, Instagram, YouTube).

    Les jetons sont chiffres au repos : les colonnes contiennent du texte
    chiffre, jamais le jeton en clair. Voir app.core.security.
    """

    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("platform", "platform_account_id", name="uq_social_platform_account"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[SocialPlatform] = mapped_column(
        Enum(SocialPlatform, name="social_platform", native_enum=False), nullable=False
    )
    platform_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    handle: Mapped[str | None] = mapped_column(String(255))

    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scopes: Mapped[str | None] = mapped_column(Text)

    user: Mapped["User"] = relationship(back_populates="social_accounts")

    @property
    def is_token_expired(self) -> bool:
        if self.token_expires_at is None:
            return False
        from datetime import UTC

        return self.token_expires_at <= datetime.now(UTC)
