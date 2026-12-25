"""Choix du moteur de voix off."""

from app.services.voice.base import VoiceClip, VoiceProvider, VoiceUnavailable
from app.services.voice.elevenlabs import ElevenLabsVoice
from app.services.voice.local import LocalVoice

__all__ = [
    "ElevenLabsVoice",
    "LocalVoice",
    "VoiceClip",
    "VoiceProvider",
    "VoiceUnavailable",
    "available_voices",
    "get_voice",
]


def get_voice() -> VoiceProvider:
    """Le meilleur moteur disponible : la qualite d'abord, le local en secours."""
    for provider in (ElevenLabsVoice(), LocalVoice()):
        if provider.is_available:
            return provider
    return LocalVoice()


def available_voices() -> list[str]:
    return [p.name for p in (ElevenLabsVoice(), LocalVoice()) if p.is_available]
