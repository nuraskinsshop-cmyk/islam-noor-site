"""Worker de production.

Processus separe de l'API : un rendu dure des minutes et ne doit jamais
occuper un worker HTTP. Lancer avec `arq app.worker.main.WorkerSettings`.
"""

import logging
import uuid
from typing import Any

from app.core.database import SessionFactory
from app.services.pipeline import load_job, run_job
from app.services.queue import redis_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)


async def executer_le_rendu(_: dict[str, Any], job_id: str) -> str:
    """Execute un travail de rendu, en reprenant les etapes deja terminees."""
    identifier = uuid.UUID(job_id)
    async with SessionFactory() as session:
        job = await load_job(session, identifier)
        if job is None:
            logger.warning("Travail %s introuvable : rien a faire.", job_id)
            return "introuvable"

        logger.info("Travail %s : demarrage (tentative %s)", job_id, job.attempt)
        await run_job(session, job)
        logger.info("Travail %s : %s", job_id, job.status)
        return str(job.status)


async def ping(_: dict[str, Any]) -> str:
    """Sonde de vie du worker."""
    return "pong"


class WorkerSettings:
    functions = [executer_le_rendu, ping]
    redis_settings = redis_settings()
    # Un rendu video peut etre long ; on ne veut pas qu'arq le tue en plein travail.
    job_timeout = 1800
    max_tries = 1  # Les reprises sont explicites, via l'API, pour rester lisibles.
    keep_result = 3600
