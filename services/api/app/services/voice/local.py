"""Voix off locale, via espeak-ng.

Ce moteur ne vise pas la qualite d'une voix commerciale : il garantit que la
chaine complete tourne sans cle d'API ni acces reseau, avec une duree reelle
mesuree. Le rendu final reste exploitable pour relire et valider un montage.
"""

from pathlib import Path

from app.services.media import MediaError, ffmpeg, probe_duration, run, tool_available
from app.services.voice.base import VoiceClip, VoiceUnavailable

NAME = "espeak-ng"

# espeak-ng nomme ses voix differemment des codes de langue de l'application.
VOICES = {"fr": "fr-fr", "ar": "ar", "en": "en-us"}
WORDS_PER_MINUTE = 150  # Diction posee, adaptee a une video pedagogique.


class LocalVoice:
    """Synthese hors ligne. Produit un fichier AAC mesurable."""

    name = NAME

    @property
    def is_available(self) -> bool:
        return tool_available("espeak-ng")

    async def synthesize(
        self, *, text: str, language: str, destination: Path
    ) -> VoiceClip:
        if not self.is_available:
            raise VoiceUnavailable("espeak-ng n'est pas installe sur ce serveur.")

        voice = VOICES.get(language, VOICES["fr"])
        raw = destination.with_suffix(".wav")

        result = await run(
            "espeak-ng",
            "-v", voice,
            "-s", str(WORDS_PER_MINUTE),
            "-w", str(raw),
            text,
            timeout=120,
        )
        if result.code != 0 or not raw.exists():
            raise VoiceUnavailable(f"espeak-ng a echoue : {result.stderr.strip()[:160]}")

        # Normalise en AAC mono : le montage attend un format unique.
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
            voice=voice,
        )
