"""Durcissement : limitation de debit et journaux.

Le point verrouille ici est double : une limite qui compte juste a cheval
sur deux fenetres, et un service qui continue de repondre quand le
compteur lui-meme tombe.
"""

import asyncio
import json
import logging
from typing import Any

import pytest
from httpx import AsyncClient
from redis.asyncio import Redis

from app.core.logging import REQUEST_ID, JsonFormatter
from app.core.ratelimit import Limit, consume
from tests.conftest import cookies_for, make_user


@pytest.fixture
async def redis() -> Any:
    client: Redis = Redis.from_url("redis://127.0.0.1:6379/9", decode_responses=True)
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


class BrokenRedis:
    """Redis en panne : toute commande echoue."""

    def pipeline(self) -> "BrokenRedis":
        return self

    def __getattr__(self, _name: str) -> Any:
        def boom(*_args: Any, **_kwargs: Any) -> Any:
            raise ConnectionError("Redis injoignable")

        return boom

    async def execute(self) -> Any:
        raise ConnectionError("Redis injoignable")


async def test_la_limite_laisse_passer_puis_refuse(redis: Redis) -> None:
    limit = Limit(actions=3, window=60)

    verdicts = [await consume(redis, key="u1", limit=limit) for _ in range(4)]

    assert [v.allowed for v in verdicts] == [True, True, True, False]
    assert [v.remaining for v in verdicts[:3]] == [2, 1, 0]
    assert verdicts[3].retry_after > 0


async def test_chaque_cle_a_son_propre_compteur(redis: Redis) -> None:
    limit = Limit(actions=1, window=60)

    assert (await consume(redis, key="u1", limit=limit)).allowed
    assert not (await consume(redis, key="u1", limit=limit)).allowed
    assert (await consume(redis, key="u2", limit=limit)).allowed, "un autre compte n'est pas puni"


async def test_un_refus_ne_consomme_pas_un_credit(redis: Redis) -> None:
    """Sinon un appelant bloque repousserait indefiniment sa propre fenetre."""
    limit = Limit(actions=2, window=2)

    await consume(redis, key="u1", limit=limit)
    await consume(redis, key="u1", limit=limit)
    for _ in range(5):
        assert not (await consume(redis, key="u1", limit=limit)).allowed

    await asyncio.sleep(2.1)
    assert (await consume(redis, key="u1", limit=limit)).allowed, "la fenetre doit s'etre videe"


async def test_la_fenetre_glisse(redis: Redis) -> None:
    """Une fenetre glissante ne laisse pas passer le double a cheval."""
    limit = Limit(actions=2, window=2)

    assert (await consume(redis, key="u1", limit=limit)).allowed
    await asyncio.sleep(1.2)
    assert (await consume(redis, key="u1", limit=limit)).allowed
    assert not (await consume(redis, key="u1", limit=limit)).allowed

    await asyncio.sleep(1.0)  # la premiere sort de la fenetre, la seconde non
    assert (await consume(redis, key="u1", limit=limit)).allowed
    assert not (await consume(redis, key="u1", limit=limit)).allowed


async def test_une_panne_du_compteur_ne_coupe_pas_le_service() -> None:
    verdict = await consume(BrokenRedis(), key="u1", limit=Limit(actions=1, window=60))  # type: ignore[arg-type]

    assert verdict.allowed, "une panne de Redis ne doit pas refuser les requetes"


async def test_la_limite_refuse_une_production_trop_frequente(
    client: AsyncClient, session: Any
) -> None:
    """Sur la vraie route, la sixieme production en dix minutes est refusee.

    La dependance est remplacee par `dependency_overrides` : remplacer
    l'attribut du module n'aurait aucun effet, FastAPI ayant deja capture
    la fonction au moment de declarer la route.
    """
    from app.api.deps import get_redis
    from app.main import app

    counter: Redis = Redis.from_url("redis://127.0.0.1:6379/9", decode_responses=True)
    await counter.flushdb()
    app.dependency_overrides[get_redis] = lambda: counter

    user = await make_user(session, email="rl@ex.com", account_id="g-rl")
    await session.commit()
    headers = cookies_for(user)

    created = await client.post(
        "/api/v1/projects", json={"idea": "Parler de patience"}, headers=headers
    )
    project_id = created.json()["id"]

    statuses = []
    for _ in range(6):
        response = await client.post(f"/api/v1/projects/{project_id}/job", headers=headers)
        statuses.append(response.status_code)

    app.dependency_overrides.clear()
    await counter.flushdb()
    await counter.aclose()

    assert statuses[: 5] == [202, 409, 409, 409, 409], f"les cinq premieres passent : {statuses}"
    assert statuses[5] == 429, f"la sixieme est refusee : {statuses}"


# --- Journaux ------------------------------------------------------------


def test_le_journal_est_une_ligne_json_exploitable() -> None:
    record = logging.LogRecord(
        "app.test", logging.INFO, __file__, 1, "Requete traitee", None, None
    )
    record.__dict__["status"] = 200
    record.__dict__["duration_ms"] = 12.5
    token = REQUEST_ID.set("abc123")

    line = json.loads(JsonFormatter().format(record))
    REQUEST_ID.reset(token)

    assert line["message"] == "Requete traitee"
    assert line["level"] == "info"
    assert line["request_id"] == "abc123"
    assert line["status"] == 200
    assert line["duration_ms"] == 12.5


def test_le_journal_porte_l_exception() -> None:
    try:
        raise ValueError("casse")
    except ValueError:
        import sys

        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "Echec", None, sys.exc_info()
        )

    line = json.loads(JsonFormatter().format(record))

    assert "ValueError: casse" in line["exception"]


async def test_chaque_reponse_porte_un_identifiant_de_requete(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.headers.get("X-Request-ID")


async def test_un_identifiant_fourni_est_conserve(client: AsyncClient) -> None:
    """Pour suivre un appel de bout en bout a travers plusieurs services."""
    response = await client.get("/api/v1/health", headers={"X-Request-ID": "trace-amont"})

    assert response.headers["X-Request-ID"] == "trace-amont"


# --- Migrations ----------------------------------------------------------


def test_les_migrations_decrivent_bien_les_modeles() -> None:
    """Aucun ecart entre le schema migre et les modeles.

    Ce test existe parce qu'une migration auto-generee s'est deja revelee
    vide : les tests passaient grace au `create_all` des tests, et seul le
    deploiement aurait decouvert les tables manquantes.

    La migration est lancee comme en vrai, en sous-processus : l'env
    Alembic du projet est asynchrone et ouvre sa propre boucle.
    """
    import os
    import subprocess
    import sys

    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from app.core.config import get_settings
    from app.core.database import Base

    asyncpg_url = str(get_settings().database_url)
    racine = asyncpg_url.rsplit("/", 1)[0]
    cible = f"{racine}/noor_schema_check"
    admin_url = (racine + "/postgres").replace("+asyncpg", "+psycopg2")

    def recreer() -> None:
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with admin.connect() as connection:
            connection.exec_driver_sql("DROP DATABASE IF EXISTS noor_schema_check")
            connection.exec_driver_sql("CREATE DATABASE noor_schema_check")
        admin.dispose()

    def supprimer() -> None:
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with admin.connect() as connection:
            connection.exec_driver_sql("DROP DATABASE IF EXISTS noor_schema_check")
        admin.dispose()

    recreer()
    try:
        migration = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env={**os.environ, "DATABASE_URL": cible},
            capture_output=True,
            text=True,
            check=False,
        )
        assert migration.returncode == 0, migration.stderr[-2000:]

        engine = create_engine(cible.replace("+asyncpg", "+psycopg2"))
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            differences = compare_metadata(context, Base.metadata)
        engine.dispose()
    finally:
        supprimer()

    assert not differences, f"migration manquante ou incomplete : {differences}"
