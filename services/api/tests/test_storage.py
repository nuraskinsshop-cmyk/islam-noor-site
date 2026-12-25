"""Stockage objet.

Les tests parlent à un vrai serveur S3 lancé en local (moto_server) : les
appels passent par le réseau et le protocole S3, pas par un bouchon de
mon propre code. C'est la seule façon de savoir si le client est juste.
"""

import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.models.enums import MediaKind
from app.models.media import MediaAsset
from app.services import media as media_service
from app.services import storage as storage_module
from app.services.storage import LocalStorage, S3Storage, StorageError


async def fetch(url: str) -> bytes:
    """Récupère une URL signée comme le ferait un navigateur."""
    async with httpx.AsyncClient(trust_env=False, timeout=15.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.content


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def s3_server() -> Iterator[str]:
    """Un serveur S3 local, le temps du module."""
    port = _free_port()
    process = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "moto.server", "-p", str(port), "-H", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    endpoint = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(endpoint, timeout=1)  # noqa: S310
            break
        except urllib.error.HTTPError:
            break  # il répond, c'est tout ce qu'on demande
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    else:
        process.kill()
        pytest.skip("Le serveur S3 de test n'a pas démarré.")

    yield endpoint
    process.terminate()
    process.wait(timeout=10)


@pytest.fixture
async def stockage(s3_server: str) -> Any:
    store = S3Storage(
        endpoint=s3_server,
        bucket=f"noor-test-{uuid.uuid4().hex[:8]}",
        access_key="cle-test",
        secret_key="secret-test",
    )
    await store.ensure_bucket()
    return store


@pytest.fixture
def fichier(tmp_path: Path) -> Path:
    chemin = tmp_path / "video.mp4"
    chemin.write_bytes(b"\x00\x01\x02" * 5000)
    return chemin


async def test_un_fichier_televerse_se_retrouve(
    stockage: S3Storage, fichier: Path, tmp_path: Path
) -> None:
    await stockage.upload(fichier, "projects/p1/video.mp4", content_type="video/mp4")

    assert await stockage.exists("projects/p1/video.mp4")
    retour = tmp_path / "retour.mp4"
    await stockage.download("projects/p1/video.mp4", retour)
    assert retour.read_bytes() == fichier.read_bytes(), "le contenu doit revenir intact"


async def test_une_cle_absente_n_existe_pas(stockage: S3Storage) -> None:
    assert not await stockage.exists("projects/p1/jamais-ecrit.mp4")


async def test_le_lien_signe_sert_le_fichier(stockage: S3Storage, fichier: Path) -> None:
    """Un lien signé doit vraiment permettre de récupérer l'objet."""
    await stockage.upload(fichier, "projects/p2/video.mp4", content_type="video/mp4")

    url = await stockage.signed_url("projects/p2/video.mp4", seconds=120)

    assert url and "X-Amz-Signature" in url, url
    assert await fetch(url) == fichier.read_bytes()


async def test_supprimer_retire_l_objet(stockage: S3Storage, fichier: Path) -> None:
    await stockage.upload(fichier, "projects/p3/video.mp4", content_type="video/mp4")

    await stockage.delete("projects/p3/video.mp4")

    assert not await stockage.exists("projects/p3/video.mp4")


async def test_un_televersement_impossible_est_signale(stockage: S3Storage) -> None:
    with pytest.raises(StorageError, match="Téléversement"):
        await stockage.upload(
            Path("/inexistant/nulle-part.mp4"), "x/y.mp4", content_type="video/mp4"
        )


async def test_un_seau_absent_fait_echouer_proprement(
    s3_server: str, fichier: Path
) -> None:
    """Une erreur du stockage ne doit pas remonter en exception brute de boto."""
    store = S3Storage(
        endpoint=s3_server,
        bucket="seau-qui-n-existe-pas",
        access_key="cle-test",
        secret_key="secret-test",
    )

    with pytest.raises(StorageError):
        await store.upload(fichier, "a/b.mp4", content_type="video/mp4")


# --- Stockage local ------------------------------------------------------


async def test_le_stockage_local_ne_signe_rien() -> None:
    """Sans stockage objet, l'API sert le fichier elle-même après contrôle."""
    local = LocalStorage()

    assert not local.is_remote
    assert await local.signed_url("x") is None
    assert await local.exists("x")


# --- Archivage d'une pièce ----------------------------------------------


async def test_une_piece_durable_est_archivee(
    stockage: S3Storage, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(storage_module, "_storage", stockage)
    project_id = uuid.uuid4()
    dossier = media_service.project_dir(project_id, "rendu")
    fichier = dossier / "video.mp4"
    fichier.write_bytes(b"\x00" * 2048)
    asset = MediaAsset(
        project_id=project_id,
        kind=MediaKind.VIDEO,
        path=media_service.relative_path(fichier),
        mime_type="video/mp4",
        bytes_size=2048,
        producer="ffmpeg",
    )

    assert await media_service.archive(asset)
    assert asset.remote_key == f"projects/{project_id}/rendu/video.mp4"
    assert await stockage.exists(asset.remote_key)


async def test_une_piece_de_travail_n_est_pas_archivee(
    stockage: S3Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refaire un fond coûte moins cher que le stocker."""
    monkeypatch.setattr(storage_module, "_storage", stockage)
    project_id = uuid.uuid4()
    fichier = media_service.project_dir(project_id, "fonds") / "fond-1.mp4"
    fichier.write_bytes(b"\x00" * 64)
    asset = MediaAsset(
        project_id=project_id,
        kind=MediaKind.FOND,
        path=media_service.relative_path(fichier),
        mime_type="video/mp4",
        bytes_size=64,
        producer="ffmpeg",
    )

    assert not await media_service.archive(asset)
    assert asset.remote_key is None


async def test_un_echec_d_archivage_ne_perd_pas_le_rendu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La vidéo existe sur le disque : l'archivage raté ne doit rien casser."""

    class StockageEnPanne:
        is_remote = True

        async def upload(self, *_a: Any, **_k: Any) -> None:
            raise StorageError("seau injoignable")

    monkeypatch.setattr(storage_module, "_storage", StockageEnPanne())
    project_id = uuid.uuid4()
    fichier = media_service.project_dir(project_id, "rendu") / "video.mp4"
    fichier.write_bytes(b"\x00" * 16)
    asset = MediaAsset(
        project_id=project_id,
        kind=MediaKind.VIDEO,
        path=media_service.relative_path(fichier),
        mime_type="video/mp4",
        bytes_size=16,
        producer="ffmpeg",
    )

    assert await media_service.archive(asset) is False
    assert asset.remote_key is None


async def test_sans_stockage_objet_rien_n_est_archive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(storage_module, "_storage", LocalStorage())
    project_id = uuid.uuid4()
    fichier = media_service.project_dir(project_id, "rendu") / "video.mp4"
    fichier.write_bytes(b"\x00" * 16)
    asset = MediaAsset(
        project_id=project_id,
        kind=MediaKind.VIDEO,
        path=media_service.relative_path(fichier),
        mime_type="video/mp4",
        bytes_size=16,
        producer="ffmpeg",
    )

    assert await media_service.archive(asset) is False
    assert asset.remote_key is None


async def test_la_route_de_telechargement_redirige_vers_le_lien_signe(
    client: Any, session: Any, stockage: S3Storage, monkeypatch: pytest.MonkeyPatch, fichier: Path
) -> None:
    """Une pièce archivée n'est pas servie par l'API : elle est redirigée."""
    from tests.conftest import cookies_for, make_project, make_user

    monkeypatch.setattr(storage_module, "_storage", stockage)
    user = await make_user(session, email="st1@ex.com", account_id="g-st1")
    project = await make_project(session, owner_id=user.id, idea="Parler de patience")
    cible = media_service.project_dir(project.id, "rendu") / "video.mp4"
    cible.write_bytes(fichier.read_bytes())
    asset = MediaAsset(
        project_id=project.id,
        kind=MediaKind.VIDEO,
        path=media_service.relative_path(cible),
        mime_type="video/mp4",
        bytes_size=cible.stat().st_size,
        producer="ffmpeg",
    )
    session.add(asset)
    await session.flush()
    assert await media_service.archive(asset)
    await session.commit()

    reponse = await client.get(
        f"/api/v1/projects/{project.id}/media/{asset.id}/fichier",
        headers=cookies_for(user),
        follow_redirects=False,
    )

    assert reponse.status_code in (302, 307)
    lien = reponse.headers["location"]
    assert "X-Amz-Signature" in lien, lien
    assert await fetch(lien) == fichier.read_bytes()


async def test_une_piece_archivee_reste_servie_si_le_disque_est_vide(
    client: Any, session: Any, stockage: S3Storage, monkeypatch: pytest.MonkeyPatch, fichier: Path
) -> None:
    """C'est tout l'intérêt : le conteneur a été remplacé, la vidéo demeure."""
    from tests.conftest import cookies_for, make_project, make_user

    monkeypatch.setattr(storage_module, "_storage", stockage)
    user = await make_user(session, email="st2@ex.com", account_id="g-st2")
    project = await make_project(session, owner_id=user.id, idea="Parler de patience")
    cible = media_service.project_dir(project.id, "rendu") / "video.mp4"
    cible.write_bytes(fichier.read_bytes())
    asset = MediaAsset(
        project_id=project.id,
        kind=MediaKind.VIDEO,
        path=media_service.relative_path(cible),
        mime_type="video/mp4",
        bytes_size=cible.stat().st_size,
        producer="ffmpeg",
    )
    session.add(asset)
    await session.flush()
    await media_service.archive(asset)
    await session.commit()
    cible.unlink()  # le disque de travail a disparu

    reponse = await client.get(
        f"/api/v1/projects/{project.id}/media/{asset.id}/fichier",
        headers=cookies_for(user),
        follow_redirects=False,
    )

    assert reponse.status_code in (302, 307), "la pièce archivée doit rester accessible"
    assert await fetch(reponse.headers["location"]) == fichier.read_bytes()


async def test_le_proprietaire_est_verifie_avant_toute_redirection(
    client: Any, session: Any, stockage: S3Storage, monkeypatch: pytest.MonkeyPatch, fichier: Path
) -> None:
    """Le lien signé ne doit jamais être remis à quelqu'un d'autre."""
    from tests.conftest import cookies_for, make_project, make_user

    monkeypatch.setattr(storage_module, "_storage", stockage)
    proprietaire = await make_user(session, email="st3@ex.com", account_id="g-st3")
    intrus = await make_user(session, email="st4@ex.com", account_id="g-st4")
    project = await make_project(session, owner_id=proprietaire.id, idea="Parler de patience")
    cible = media_service.project_dir(project.id, "rendu") / "video.mp4"
    cible.write_bytes(fichier.read_bytes())
    asset = MediaAsset(
        project_id=project.id,
        kind=MediaKind.VIDEO,
        path=media_service.relative_path(cible),
        mime_type="video/mp4",
        bytes_size=cible.stat().st_size,
        producer="ffmpeg",
    )
    session.add(asset)
    await session.flush()
    await media_service.archive(asset)
    await session.commit()

    reponse = await client.get(
        f"/api/v1/projects/{project.id}/media/{asset.id}/fichier",
        headers=cookies_for(intrus),
        follow_redirects=False,
    )

    assert reponse.status_code == 404
    assert "location" not in reponse.headers


def test_deux_pieces_de_meme_nom_ne_se_chevauchent_pas() -> None:
    """`rendu/video.mp4` et `fonds/video.mp4` doivent rester distincts."""
    project_id = uuid.uuid4()

    rendu = media_service.remote_key_for(project_id, f"projects/{project_id}/rendu/video.mp4")
    fond = media_service.remote_key_for(project_id, f"projects/{project_id}/fonds/video.mp4")

    assert rendu != fond
