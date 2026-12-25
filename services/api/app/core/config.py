from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    environment: Literal["local", "staging", "production"] = "local"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database_url: PostgresDsn
    redis_url: RedisDsn

    session_secret: str = Field(min_length=32)
    token_encryption_key: str = Field(min_length=32)
    # localhost et 127.0.0.1 sont deux origines distinctes pour le navigateur :
    # en lister une seule casse silencieusement les appels depuis l'autre.
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # Adresses publiques : le callback OAuth revient sur l'API, puis renvoie
    # l'utilisateur sur le frontend. Les deux doivent etre joignables de l'exterieur.
    frontend_url: str = "http://localhost:3000"
    public_api_url: str = "http://localhost:8000"

    google_client_id: str = ""
    google_client_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""

    # Rattachement du compte de publication. La cle est publique, le
    # secret ne l'est pas : il ne sort jamais du serveur.
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""

    storage_endpoint: str = ""
    storage_bucket: str = "noor-studio"
    storage_access_key: str = ""
    storage_secret_key: str = ""

    llm_api_key: str = ""
    llm_model: str = "claude-sonnet-4-5"

    # Stockage local des fichiers produits (voix, sous-titres, video).
    log_level: str = "INFO"
    storage_dir: str = "./var/media"

    # Synthese vocale. Sans cle, la chaine bascule sur espeak-ng.
    tts_api_key: str | None = None
    tts_voice_id: str | None = None
    tts_model: str = "eleven_multilingual_v2"

    # Jeux de donnees du corpus. Configurables : le texte des sources ne doit
    # jamais etre code en dur dans l'application.
    corpus_quran_arabic_url: str = (
        "https://raw.githubusercontent.com/fawazahmed0/quran-api/1/"
        "editions/ara-quranacademy.json"
    )
    corpus_quran_french_url: str = (
        "https://raw.githubusercontent.com/fawazahmed0/quran-api/1/"
        "editions/fra-muhammadhamidul.json"
    )
    corpus_quran_info_url: str = (
        "https://raw.githubusercontent.com/fawazahmed0/quran-api/1/info.json"
    )

    render_max_duration_seconds: int = 180
    render_width: int = 1080
    render_height: int = 1920
    render_fps: int = 30

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
