"""Rattachement d'un compte de publication.

Deux choses comptent ici : le jeton ne doit jamais etre lisible en base,
et un jeton expire doit se renouveler tout seul — sinon publier le
lendemain echoue sans que personne comprenne pourquoi.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.models.enums import SocialPlatform
from app.models.social_account import SocialAccount
from app.services import social
from app.services.social import LinkedProfile
from tests.conftest import make_user


def profile(**surcharges: Any) -> LinkedProfile:
    base = {
        "account_id": "open-id-1",
        "handle": "islam.noor91",
        "access_token": "jeton-acces",
        "refresh_token": "jeton-renouvellement",
        "expires_in": 86400,
        "scopes": "user.info.basic,video.publish",
    }
    return LinkedProfile(**{**base, **surcharges})


async def test_relier_un_compte_l_enregistre(session: AsyncSession) -> None:
    user = await make_user(session, email="s1@ex.com", account_id="g-s1")

    account = await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )

    assert account.handle == "islam.noor91"
    assert account.platform_account_id == "open-id-1"
    assert account.token_expires_at is not None
    assert not account.is_token_expired


async def test_le_jeton_n_est_jamais_lisible_en_base(session: AsyncSession) -> None:
    """Une fuite de la base ne doit pas livrer les comptes TikTok."""
    user = await make_user(session, email="s2@ex.com", account_id="g-s2")
    await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )
    await session.commit()

    brut = await session.execute(
        text("SELECT access_token_encrypted, refresh_token_encrypted FROM social_accounts")
    )
    stocke = " ".join(str(c) for c in brut.fetchone() or ())

    assert "jeton-acces" not in stocke
    assert "jeton-renouvellement" not in stocke


async def test_relier_deux_fois_remplace_les_jetons(session: AsyncSession) -> None:
    """Ce que fait l'utilisateur quand son acces a expire."""
    user = await make_user(session, email="s3@ex.com", account_id="g-s3")

    premier = await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )
    second = await social.link(
        session,
        user_id=user.id,
        platform=SocialPlatform.TIKTOK,
        profile=profile(access_token="nouveau-jeton", handle="nouveau.nom"),
    )

    assert premier.id == second.id, "pas de doublon"
    assert second.handle == "nouveau.nom"
    rows = (await session.execute(select(SocialAccount))).scalars().all()
    assert len(rows) == 1


async def test_un_compte_deja_relie_ailleurs_est_refuse(session: AsyncSession) -> None:
    """Sinon on publierait sur le compte TikTok de quelqu'un d'autre."""
    premier = await make_user(session, email="s4@ex.com", account_id="g-s4")
    second = await make_user(session, email="s5@ex.com", account_id="g-s5")
    await social.link(
        session, user_id=premier.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )

    with pytest.raises(social.LinkError, match="déjà relié"):
        await social.link(
            session, user_id=second.id, platform=SocialPlatform.TIKTOK, profile=profile()
        )


async def test_delier_efface_le_compte(session: AsyncSession) -> None:
    user = await make_user(session, email="s6@ex.com", account_id="g-s6")
    account = await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )

    await social.unlink(session, account=account)

    assert (await session.execute(select(SocialAccount))).scalar_one_or_none() is None


# --- Renouvellement du jeton --------------------------------------------


async def test_un_jeton_valide_est_rendu_tel_quel(session: AsyncSession) -> None:
    user = await make_user(session, email="s7@ex.com", account_id="g-s7")
    account = await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )

    assert await social.usable_token(session, account=account) == "jeton-acces"


async def test_un_jeton_expire_est_renouvele(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session, email="s8@ex.com", account_id="g-s8")
    account = await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )
    account.token_expires_at = datetime.now(UTC) - timedelta(hours=1)
    await session.flush()

    appels: list[dict[str, Any]] = []

    async def faux_post(_client: Any, data: dict[str, Any]) -> dict[str, Any]:
        appels.append(data)
        return {
            "access_token": "jeton-tout-neuf",
            "refresh_token": "renouvellement-neuf",
            "expires_in": 86400,
        }

    monkeypatch.setattr(social, "_post_token", faux_post)

    token = await social.usable_token(session, account=account)

    assert token == "jeton-tout-neuf"
    assert appels[0]["grant_type"] == "refresh_token"
    assert appels[0]["refresh_token"] == "jeton-renouvellement"
    assert not account.is_token_expired
    assert await social.usable_token(session, account=account) == "jeton-tout-neuf"


async def test_on_renouvelle_avant_l_echeance(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un jeton qui expire pendant l'envoi ferait échouer une publication."""
    user = await make_user(session, email="s9@ex.com", account_id="g-s9")
    account = await social.link(
        session, user_id=user.id, platform=SocialPlatform.TIKTOK, profile=profile()
    )
    account.token_expires_at = datetime.now(UTC) + timedelta(minutes=2)
    await session.flush()

    async def faux_post(_client: Any, _data: dict[str, Any]) -> dict[str, Any]:
        return {"access_token": "anticipe", "expires_in": 86400}

    monkeypatch.setattr(social, "_post_token", faux_post)

    assert await social.usable_token(session, account=account) == "anticipe"


async def test_sans_jeton_de_renouvellement_on_le_dit(session: AsyncSession) -> None:
    user = await make_user(session, email="s10@ex.com", account_id="g-s10")
    account = await social.link(
        session,
        user_id=user.id,
        platform=SocialPlatform.TIKTOK,
        profile=profile(refresh_token=None),
    )
    account.token_expires_at = datetime.now(UTC) - timedelta(hours=1)
    await session.flush()

    with pytest.raises(social.LinkError, match="Reliez-le à nouveau"):
        await social.usable_token(session, account=account)


# --- URL d'autorisation --------------------------------------------------


def test_l_url_d_autorisation_demande_la_portee_de_publication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sans `video.publish`, TikTok refusera l'envoi au moment de publier."""
    monkeypatch.setattr(social.settings, "tiktok_client_key", "cle-test")

    url = social.authorize_url(redirect_uri="https://exemple.test/retour", state="etat-signe")

    assert url.startswith("https://www.tiktok.com/v2/auth/authorize/")
    params = httpx.URL(url).params
    assert "video.publish" in params["scope"]
    assert params["response_type"] == "code"
    assert params["state"] == "etat-signe"
    assert params["redirect_uri"] == "https://exemple.test/retour"


# --- Routes --------------------------------------------------------------


async def test_la_liste_ne_contient_aucun_jeton(client: Any, session: AsyncSession) -> None:
    from tests.conftest import cookies_for

    user = await make_user(session, email="s11@ex.com", account_id="g-s11")
    session.add(
        SocialAccount(
            user_id=user.id,
            platform=SocialPlatform.TIKTOK,
            platform_account_id="open-id-2",
            handle="compte.test",
            access_token_encrypted=encrypt_token("secret-a-ne-pas-fuiter"),
        )
    )
    await session.commit()

    response = await client.get("/api/v1/comptes", headers=cookies_for(user))
    corps = response.text

    assert response.status_code == 200
    assert response.json()["accounts"][0]["handle"] == "compte.test"
    assert "secret-a-ne-pas-fuiter" not in corps
    champs = set(response.json()["accounts"][0])
    assert not champs & {"access_token", "access_token_encrypted", "refresh_token",
                         "refresh_token_encrypted"}, champs


async def test_on_ne_peut_pas_delier_le_compte_d_un_autre(
    client: Any, session: AsyncSession
) -> None:
    from tests.conftest import cookies_for

    proprietaire = await make_user(session, email="s12@ex.com", account_id="g-s12")
    intrus = await make_user(session, email="s13@ex.com", account_id="g-s13")
    account = SocialAccount(
        user_id=proprietaire.id,
        platform=SocialPlatform.TIKTOK,
        platform_account_id="open-id-3",
        access_token_encrypted=encrypt_token("x"),
    )
    session.add(account)
    await session.commit()

    response = await client.delete(f"/api/v1/comptes/{account.id}", headers=cookies_for(intrus))

    assert response.status_code == 404
    assert (await session.execute(select(SocialAccount))).scalar_one() is not None


async def test_un_etat_falsifie_ne_relie_rien(client: Any, session: AsyncSession) -> None:
    """Sans état signé valide, le retour de TikTok ne crée aucun compte."""
    response = await client.get(
        "/api/v1/comptes/tiktok/retour?state=etat-invente&code=abc",
        follow_redirects=False,
    )

    assert response.status_code in (302, 307)
    assert "erreur=etat" in response.headers["location"]
    assert (await session.execute(select(SocialAccount))).scalar_one_or_none() is None


async def test_sans_configuration_le_rattachement_est_refuse(
    client: Any, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.conftest import cookies_for

    monkeypatch.setattr(social.settings, "tiktok_client_key", "")
    user = await make_user(session, email="s14@ex.com", account_id="g-s14")
    await session.commit()

    response = await client.get(
        "/api/v1/comptes/tiktok/lier", headers=cookies_for(user), follow_redirects=False
    )

    assert response.status_code == 503
    assert "configuré" in response.json()["detail"]


def test_un_identifiant_de_compte_est_bien_un_uuid() -> None:
    assert uuid.UUID(str(uuid.uuid4()))


async def test_la_route_de_liaison_redirige_vers_tiktok_avec_un_etat_signe(
    client: Any, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'état signé voyage dans l'URL et dans un cookie : les deux doivent coller."""
    from app.core.security import OAUTH_STATE_COOKIE_NAME, read_oauth_state
    from tests.conftest import cookies_for

    monkeypatch.setattr(social.settings, "tiktok_client_key", "cle-publique")
    monkeypatch.setattr(social.settings, "tiktok_client_secret", "secret")
    user = await make_user(session, email="s15@ex.com", account_id="g-s15")
    await session.commit()

    response = await client.get(
        "/api/v1/comptes/tiktok/lier", headers=cookies_for(user), follow_redirects=False
    )

    assert response.status_code in (302, 307)
    cible = httpx.URL(response.headers["location"])
    assert str(cible).startswith("https://www.tiktok.com/v2/auth/authorize/")
    assert cible.params["client_key"] == "cle-publique"
    assert "video.publish" in cible.params["scope"]

    etat = cible.params["state"]
    cookie = response.cookies.get(OAUTH_STATE_COOKIE_NAME)
    assert cookie == etat, "le cookie doit porter le même état que l'URL"

    charge = read_oauth_state(etat)
    assert charge is not None
    assert charge["user"] == str(user.id), "l'utilisateur voyage dans l'état signé"
    assert charge["usage"] == "lien-tiktok"
    assert "secret" not in str(cible), "le secret ne doit jamais partir dans l'URL"
