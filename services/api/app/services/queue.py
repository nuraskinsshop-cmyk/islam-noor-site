"""Mise en file des travaux de rendu.

L'API ne rend pas la video : elle depose un travail et rend la main. Le worker
(`app.worker.main`) le prend en charge. Si Redis est injoignable, l'appelant
doit le savoir plutot que de croire le travail parti.
"""

import logging
import uuid

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

RUN_JOB_TASK = "executer_le_rendu"


class QueueUnavailable(Exception):
    """La file n'est pas joignable : le travail n'a pas ete depose."""


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(str(settings.redis_url))


async def enqueue_job(job_id: uuid.UUID) -> str:
    """Depose un travail. Retourne l'identifiant de la tache dans la file."""
    pool: ArqRedis | None = None
    try:
        pool = await create_pool(redis_settings())
        enqueued = await pool.enqueue_job(RUN_JOB_TASK, str(job_id))
    except Exception as error:  # noqa: BLE001 - toute panne de file doit remonter
        logger.warning("Mise en file impossible pour %s : %s", job_id, error)
        raise QueueUnavailable(
            "La file de production est injoignable. Verifiez que Redis tourne."
        ) from error
    finally:
        if pool is not None:
            await pool.aclose()

    if enqueued is None:
        raise QueueUnavailable("La file a refuse le travail.")
    return enqueued.job_id
