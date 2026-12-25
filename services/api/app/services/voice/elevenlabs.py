"""Voix off ElevenLabs.

Moteur retenu quand une cle est configuree : la qualite de diction change
radicalement le rendu d'une video courte. Sans cle, la chaine bascule sur le
moteur local sans rien casser.
"""

from pathlib import Path

import httpx

from app.core.config import get_settings
from app.services.media import MediaError, ffmpeg, probe_duration
from app.services.voice.base import VoiceClip, VoiceUnavailable

settings = get_settings()

NAME = "elevenlabs"
API_URL = "https://api.elevenlabs.io/v1/text-to-speech"


class ElevenLabsVoice:
    """Appelle l'API de synthese et normalise le resultat."""

    name = NAME

    @property
    def is_available(self) -> bool:
        return bool(settings.tts_api_key and settings.tts_voice_id)

    async def synthesize(
        self, *, text: str, language: str, destination: Path
    ) -> VoiceClip:
        if not self.is_available:
            raise VoiceUnavailable("Aucune cle de synthese vocale n'est configuree.")

        voice_id = settings.tts_voice_id or ""
        payload = {
            "text": text,
            "model_id": settings.tts_model,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }

        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(
                    f"{API_URL}/{voice_id}",
                    json=payload,
                    headers={
                        "xi-api-key": settings.tts_api_key or "",
                        "accept": "audio/mpeg",
                    },
                )
        except httpx.HTTPError as error:
            raise VoiceUnavailable(f"Service de voix injoignable : {error}") from error

        if response.status_code != httpx.codes.OK:
            raise VoiceUnavailable(
                f"Le service de voix a repondu {response.status_code}: "
                f"{response.text[:160]}"
            )

        raw = destination.with_suffix(".mp3")
        raw.write_bytes(response.content)
        try:
            await ffmpeg("-i", str(raw), "-ac", "1", "-ar", "44100", "-c:a", "aac",
                         "-b:a", "128k", str(destination))
        except MediaError as error:
            raise VoiceUnavailable(str(error)) from error
        finally:
            raw.unlink(missing_ok=True)

        return VoiceClip(
            path=destination,
            duration_seconds=await probe_duration(destination),
            provider=self.name,
            voice=voice_id,
        )
