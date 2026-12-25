"""La session protege l'API, et la propriete cloisonne les donnees."""

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import SESSION_COOKIE_NAME
from app.models.enums import AuthProvider
from app.services.users import resolve_or_create_user
from tests.conftest import API, cookies_for, make_user


async def test_sans_cookie_la_requete_est_refusee(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{API}/auth/me")).status_code == 401


async def test_un_cookie_non_signe_est_refuse(client: httpx.AsyncClient) -> None:
    response = await client.get(
        f"{API}/auth/me", headers={"Cookie": f"{SESSION_COOKIE_NAME}=valeur-forgee"}
    )
    assert response.status_code == 401


async def test_le_profil_n_expose_aucun_secret(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="alice@example.com", account_id="g-alice")

    response = await client.get(f"{API}/auth/me", headers=cookies_for(user))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert body["quota_remaining"] == 30
    assert not {"access_token", "refresh_token", "provider_account_id"} & set(body)


async def test_un_compte_inactif_perd_sa_session(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="banni@example.com", account_id="g-banni")
    user.is_active = False
    await session.commit()

    assert (await client.get(f"{API}/auth/me", headers=cookies_for(user))).status_code == 401


async def test_un_second_fournisseur_rejoint_le_meme_compte(session: AsyncSession) -> None:
    first = await make_user(session, email="dup@example.com", account_id="g-dup")

    second = await resolve_or_create_user(
        session,
        provider=AuthProvider.GITHUB,
        provider_account_id="gh-dup",
        email="DUP@example.com",
        display_name="Dup",
    )
    await session.commit()

    assert second.id == first.id, "une 2e connexion ne doit pas dupliquer le compte"


async def test_un_fournisseur_non_configure_est_annonce(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{API}/auth/providers")).json()["available"] == []
    assert (await client.get(f"{API}/auth/google/login")).status_code == 503


@pytest.mark.parametrize(
    ("payload", "raison"),
    [
        ({"idea": "court"}, "idee trop courte"),
        ({"idea": "Une idee bien assez longue.", "language": "de"}, "langue non supportee"),
        ({"idea": "Une idee bien assez longue.", "target_duration_seconds": 600}, "trop long"),
    ],
)
async def test_les_entrees_invalides_sont_rejetees(
    client: httpx.AsyncClient, session: AsyncSession, payload: dict[str, object], raison: str
) -> None:
    user = await make_user(session, email="v@example.com", account_id="g-v")

    response = await client.post(f"{API}/projects", headers=cookies_for(user), json=payload)

    assert response.status_code == 422, raison


async def test_le_titre_est_derive_de_l_idee(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="t@example.com", account_id="g-t")

    response = await client.post(
        f"{API}/projects",
        headers=cookies_for(user),
        json={"idea": "Explique la patience. Puis cite un verset."},
    )

    assert response.status_code == 201
    assert response.json()["title"] == "Explique la patience"


async def test_un_projet_survit_a_la_reconnexion(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    """Le livrable de l'etape 1 : creer un projet et le retrouver apres reconnexion."""
    user = await make_user(session, email="p@example.com", account_id="g-p")
    created = await client.post(
        f"{API}/projects",
        headers=cookies_for(user),
        json={"idea": "Un rappel sur la gratitude au quotidien."},
    )
    assert created.status_code == 201

    # Nouvelle session, meme compte : le cookie precedent est oublie.
    found = await client.get(f"{API}/projects", headers=cookies_for(user))

    assert found.json()["total"] == 1
    assert found.json()["items"][0]["id"] == created.json()["id"]


async def test_un_tiers_ne_voit_ni_ne_touche_le_projet(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    owner = await make_user(session, email="owner@example.com", account_id="g-owner")
    intruder = await make_user(session, email="intrus@example.com", account_id="g-intrus")

    created = await client.post(
        f"{API}/projects",
        headers=cookies_for(owner),
        json={"idea": "Une idee qui appartient a son auteur."},
    )
    project_id = created.json()["id"]
    theirs = cookies_for(intruder)

    assert (await client.get(f"{API}/projects", headers=theirs)).json()["total"] == 0
    assert (await client.get(f"{API}/projects/{project_id}", headers=theirs)).status_code == 404
    assert (
        await client.patch(
            f"{API}/projects/{project_id}", headers=theirs, json={"title": "Detourne"}
        )
    ).status_code == 404
    assert (
        await client.delete(f"{API}/projects/{project_id}", headers=theirs)
    ).status_code == 404

    # Le projet est intact pour son proprietaire.
    assert (
        await client.get(f"{API}/projects/{project_id}", headers=cookies_for(owner))
    ).status_code == 200


async def test_la_mise_a_jour_est_partielle(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, email="u@example.com", account_id="g-u")
    created = await client.post(
        f"{API}/projects",
        headers=cookies_for(user),
        json={"idea": "Une idee initiale assez longue."},
    )
    project = created.json()

    response = await client.patch(
        f"{API}/projects/{project['id']}",
        headers=cookies_for(user),
        json={"status": "a_valider"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "a_valider"
    assert response.json()["idea"] == project["idea"], "les champs omis ne bougent pas"


async def test_le_filtre_par_statut(client: httpx.AsyncClient, session: AsyncSession) -> None:
    user = await make_user(session, email="f@example.com", account_id="g-f")
    cookies = cookies_for(user)
    created = await client.post(
        f"{API}/projects", headers=cookies, json={"idea": "Une premiere idee assez longue."}
    )
    await client.post(
        f"{API}/projects", headers=cookies, json={"idea": "Une seconde idee assez longue."}
    )
    await client.patch(
        f"{API}/projects/{created.json()['id']}", headers=cookies, json={"status": "pret"}
    )

    assert (await client.get(f"{API}/projects?statut=pret", headers=cookies)).json()["total"] == 1
    assert (
        await client.get(f"{API}/projects?statut=brouillon", headers=cookies)
    ).json()["total"] == 1
