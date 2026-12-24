"""Connecteur TikTok, via l'API Content Posting.

L'envoi se fait en trois temps : on initialise un transfert, on televerse le
fichier, puis on verifie l'etat. Chaque etape peut echouer separement, et la
distinction entre une panne passagere (a reessayer) et un refus definitif
(a ne pas reessayer) est faite ici, pas par l'appelant.
"""

import asyncio
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from app.models.enums import SocialPlatform
from app.services.publishing.base import PublishError, PublishResult

logger = logging.getLogger(__name__)

API_ROOT = "https://open.tiktokapis.com/v2"
INIT_URL = f"{API_ROOT}/post/publish/video/init/"
STATUS_URL = f"{API_ROOT}/post/publish/status/fetch/"

# Codes au-dela desquels reessayer n'a pas de sens : le refus est definitif.
PERMANENT_STATUSES = {400, 401, 403, 404, 422}
CAPTION_MAX = 2200
UPLOAD_CHUNK = 1024 * 1024  # 1 Mo : on ne charge jamais la video entiere en memoire.


def _file_size(path: Path) -> int:
    return path.stat().st_size


def _stream(path: Path) -> Iterator[bytes]:
    """Lit la video par morceaux : un rendu de 60 s peut peser des dizaines de Mo."""
    with path.open("rb") as handle:
        while chunk := handle.read(UPLOAD_CHUNK):
            yield chunk


class TikTokPublisher:
    """Televerse une video sur le compte TikTok lie."""

    platform = SocialPlatform.TIKTOK
    name = "tiktok"

    @property
    def is_available(self) -> bool:
        # Le connecteur n'a pas de configuration propre : il lui faut un
        # compte lie, verifie par l'appelant au moment de l'envoi.
        return True

    async def publish(
        self, *, video: Path, caption: str, access_token: str
    ) -> PublishResult:
        # Les acces disque passent par un thread : la boucle asyncio sert
        # d'autres requetes pendant ce temps.
        try:
            size = await asyncio.to_thread(_file_size, video)
        except OSError as error:
            raise PublishError(f"Le fichier {video.name} est introuvable.") from error
        if size == 0:
            raise PublishError("La video est vide.")

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        }
        init_payload = {
            "post_info": {
                "title": caption[:CAPTION_MAX],
                "privacy_level": "SELF_ONLY",
                "disable_comment": False,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": size,
                "total_chunk_count": 1,
            },
        }

        async with httpx.AsyncClient(timeout=300) as client:
            body = await self._post(client, INIT_URL, init_payload, headers)
            data = body.get("data") or {}
            upload_url = data.get("upload_url")
            publish_id = data.get("publish_id")
            if not upload_url or not publish_id:
                raise PublishError(f"Reponse d'initialisation inattendue : {body}")

            try:
                upload = await client.put(
                    upload_url,
                    content=_stream(video),
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes 0-{size - 1}/{size}",
                    },
                )
            except httpx.HTTPError as error:
                raise PublishError(f"Televersement interrompu : {error}", retryable=True) from error

            if upload.status_code not in {200, 201, 202}:
                raise PublishError(
                    f"Televersement refuse ({upload.status_code}).",
                    retryable=upload.status_code not in PERMANENT_STATUSES,
                    http_status=upload.status_code,
                )

            state = await self._post(
                client, STATUS_URL, {"publish_id": publish_id}, headers, tolerate_errors=True
            )

        return PublishResult(
            external_id=str(publish_id),
            external_url=None,  # TikTok ne rend l'URL publique qu'apres traitement.
            http_status=upload.status_code,
            detail={"status": (state.get("data") or {}).get("status")},
        )

    async def _post(
        self,
        client: httpx.AsyncClient,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        *,
        tolerate_errors: bool = False,
    ) -> dict[str, Any]:
        try:
            response = await client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as error:
            if tolerate_errors:
                return {}
            raise PublishError(f"TikTok injoignable : {error}", retryable=True) from error

        if response.status_code != httpx.codes.OK:
            if tolerate_errors:
                return {}
            raise PublishError(
                f"TikTok a repondu {response.status_code} : {response.text[:200]}",
                retryable=response.status_code not in PERMANENT_STATUSES,
                http_status=response.status_code,
            )

        body: dict[str, Any] = response.json()
        refusal = body.get("error") or {}
        if refusal.get("code") not in (None, "ok"):
            raise PublishError(
                f"TikTok a refuse : {refusal.get('message') or refusal.get('code')}",
                retryable=False,
                http_status=response.status_code,
            )
        return body
