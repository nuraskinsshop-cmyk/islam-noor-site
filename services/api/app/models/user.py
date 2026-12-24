import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import AuthProvider, UserRole
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.social_account import SocialAccount


class User(UUIDMixin, TimestampMixin, Base):
    """Compte utilisateur. Aucun mot de passe : l'identite vient d'un fournisseur OAuth."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(1024))
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False),
        default=UserRole.MEMBRE,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Les couts d'inference sont factures a l'usage : le quota est obligatoire des la v1.
    monthly_video_quota: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    videos_used_this_period: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quota_period_start: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)

    identities: Mapped[list["OAuthIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    social_accounts: Mapped[list["SocialAccount"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    projects: Mapped[list["Project"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def quota_remaining(self) -> int:
        return max(0, self.monthly_video_quota - self.videos_used_this_period)


class OAuthIdentity(UUIDMixin, TimestampMixin, Base):
    """Rattache un compte a un fournisseur de connexion (Google, GitHub).

    Distinct de SocialAccount : ceci sert a se connecter, pas a publier.
    Aucun jeton d'acces n'est conserve ici, la connexion ne le requiert pas.
    """

    __tablename__ = "oauth_identities"
    __table_args__ = (
        UniqueConstraint("provider", "provider_account_id", name="uq_identity_provider_account"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[AuthProvider] = mapped_column(
        Enum(AuthProvider, name="auth_provider", native_enum=False), nullable=False
    )
    provider_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_email: Mapped[str | None] = mapped_column(String(320))

    user: Mapped["User"] = relationship(back_populates="identities")
