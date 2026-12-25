"""Stockage des médias : disque local ou objet compatible S3.

Pourquoi les deux. FFmpeg travaille sur des fichiers réels : une vidéo
verticale d'une minute, c'est des milliers d'images qui doivent rester
sur un disque, pas transiter par la mémoire. La chaîne de production
écrit donc toujours en local.

Mais le disque d'un conteneur est éphémère. Les pièces qu'on veut garder
— la vidéo finale, sa miniature, la voix off, les sous-titres — sont
donc téléversées vers un stockage objet dès qu'il est configuré.

Supabase Storage expose une interface compatible S3 : une seule
implémentation couvre les deux, il suffit de pointer `STORAGE_ENDPOINT`
vers l'un ou l'autre.
"""

import asyncio
import logging
from pathlib import Path
from typing import Any, Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# Durée d'un lien signé. Assez pour regarder ou télécharger la vidéo,
# trop court pour qu'un lien copié circule longtemps.
URL_TTL_SECONDS = 3600


class StorageError(Exception):
    """Le stockage objet a refusé l'opération."""


class Storage(Protocol):
    """Ce que la chaîne attend d'un stockage, quel qu'il soit."""

    @property
    def is_remote(self) -> bool: ...

    async def upload(self, local: Path, key: str, *, content_type: str) -> None: ...

    async def download(self, key: str, local: Path) -> None: ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...

    async def signed_url(self, key: str, *, seconds: int = URL_TTL_SECONDS) -> str | None: ...


class LocalStorage:
    """Le disque. Les fichiers sont déjà là : téléverser ne fait rien.

    `signed_url` ne rend rien : l'API sert alors le fichier elle-même,
    après avoir vérifié que le projet appartient bien au demandeur.
    """

    @property
    def is_remote(self) -> bool:
        return False

    async def upload(self, local: Path, key: str, *, content_type: str) -> None:
        return None

    async def download(self, key: str, local: Path) -> None:
        return None

    async def delete(self, key: str) -> None:
        return None

    async def exists(self, key: str) -> bool:
        return True

    async def signed_url(self, key: str, *, seconds: int = URL_TTL_SECONDS) -> str | None:
        return None


class S3Storage:
    """Stockage objet compatible S3 : AWS, Supabase, MinIO, Scaleway…

    boto3 est synchrone ; chaque appel passe par un thread pour ne pas
    bloquer la boucle pendant le téléversement d'une vidéo de plusieurs
    mégaoctets.
    """

    def __init__(
        self,
        *,
        endpoint: str,
        bucket: str,
        access_key: str,
        secret_key: str,
        region: str = "us-east-1",
    ) -> None:
        self.bucket = bucket
        self._endpoint = endpoint
        self._access_key = access_key
        self._secret_key = secret_key
        self._region = region
        self._client: Any = None

    @property
    def is_remote(self) -> bool:
        return True

    def _build(self) -> Any:
        import boto3
        from botocore.config import Config

        return boto3.client(
            "s3",
            endpoint_url=self._endpoint or None,
            aws_access_key_id=self._access_key,
            aws_secret_access_key=self._secret_key,
            region_name=self._region,
            # `path` plutôt que `virtual` : Supabase et MinIO servent les
            # seaux par le chemin, pas par un sous-domaine.
            config=Config(s3={"addressing_style": "path"}, signature_version="s3v4"),
        )

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = self._build()
        return self._client

    async def _call(self, name: str, **kwargs: Any) -> Any:
        from botocore.exceptions import BotoCoreError, ClientError

        def run() -> Any:
            return getattr(self.client, name)(**kwargs)

        try:
            return await asyncio.to_thread(run)
        except (BotoCoreError, ClientError) as error:
            raise StorageError(f"Stockage objet : {name} a échoué ({error}).") from error

    async def ensure_bucket(self) -> None:
        """Crée le seau s'il manque. Appelé au démarrage, pas à chaque envoi."""
        from botocore.exceptions import ClientError

        def run() -> None:
            try:
                self.client.head_bucket(Bucket=self.bucket)
            except ClientError:
                self.client.create_bucket(Bucket=self.bucket)

        await asyncio.to_thread(run)

    async def upload(self, local: Path, key: str, *, content_type: str) -> None:
        def run() -> None:
            # `upload_file` découpe les gros fichiers tout seul : une vidéo
            # n'est jamais chargée entière en mémoire.
            self.client.upload_file(
                str(local), self.bucket, key, ExtraArgs={"ContentType": content_type}
            )

        # `S3UploadFailedError` est propre a boto3 et n'herite pas de
        # `ClientError` : sans elle, un seau mal configure ferait tomber
        # l'etape de rendu au lieu d'etre signale comme une erreur de
        # stockage.
        from boto3.exceptions import S3UploadFailedError
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            await asyncio.to_thread(run)
        except (S3UploadFailedError, BotoCoreError, ClientError, OSError) as error:
            raise StorageError(f"Téléversement de {key} impossible ({error}).") from error
        logger.info("Média téléversé", extra={"key": key, "bucket": self.bucket})

    async def download(self, key: str, local: Path) -> None:
        def run() -> None:
            local.parent.mkdir(parents=True, exist_ok=True)
            self.client.download_file(self.bucket, key, str(local))

        from boto3.exceptions import Boto3Error
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            await asyncio.to_thread(run)
        except (Boto3Error, BotoCoreError, ClientError, OSError) as error:
            raise StorageError(f"Récupération de {key} impossible ({error}).") from error

    async def delete(self, key: str) -> None:
        await self._call("delete_object", Bucket=self.bucket, Key=key)

    async def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        def run() -> bool:
            try:
                self.client.head_object(Bucket=self.bucket, Key=key)
            except ClientError:
                return False
            return True

        return bool(await asyncio.to_thread(run))

    async def signed_url(self, key: str, *, seconds: int = URL_TTL_SECONDS) -> str | None:
        def run() -> str:
            return str(
                self.client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": self.bucket, "Key": key},
                    ExpiresIn=seconds,
                )
            )

        return await asyncio.to_thread(run)


_storage: Storage | None = None


def is_configured() -> bool:
    """Vrai si un stockage objet est renseigné."""
    return bool(settings.storage_access_key and settings.storage_secret_key)


def get_storage() -> Storage:
    """Le stockage de ce serveur. Objet s'il est configuré, disque sinon."""
    global _storage
    if _storage is None:
        _storage = (
            S3Storage(
                endpoint=settings.storage_endpoint,
                bucket=settings.storage_bucket,
                access_key=settings.storage_access_key,
                secret_key=settings.storage_secret_key,
            )
            if is_configured()
            else LocalStorage()
        )
        logger.info(
            "Stockage des médias : %s", "objet" if _storage.is_remote else "disque local"
        )
    return _storage


def reset_storage() -> None:
    """Oublie le stockage mémorisé. Utile aux tests et après un changement."""
    global _storage
    _storage = None
