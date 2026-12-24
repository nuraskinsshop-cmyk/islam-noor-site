"""Contrat commun aux connecteurs de publication."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.models.enums import SocialPlatform


class PublishError(Exception):
    """L'envoi a echoue. `retryable` dit si reessayer a un sens."""

    def __init__(
        self, message: str, *, retryable: bool = False, http_status: int | None = None
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.http_status = http_status


@dataclass(slots=True)
class PublishResult:
    """Ce que la plateforme a repondu."""

    external_id: str
    external_url: str | None = None
    http_status: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)


class Publisher(Protocol):
    """Un connecteur de plateforme."""

    platform: SocialPlatform
    name: str

    @property
    def is_available(self) -> bool: ...

    async def publish(
        self, *, video: Path, caption: str, access_token: str
    ) -> PublishResult: ...
