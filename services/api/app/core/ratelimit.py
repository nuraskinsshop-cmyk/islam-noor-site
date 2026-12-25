"""Limitation de debit.

Le cout d'une production est reel : CPU de rendu, appels d'inference,
bande passante. Le quota mensuel protege le budget sur la duree ; cette
limite-ci protege l'instant, contre une boucle ou un script lance par
inadvertance.

Le compteur vit dans Redis, pas en memoire du processus : deux instances
de l'API doivent partager la meme limite, sinon en avoir deux la double.
Quand Redis est indisponible, on laisse passer : une panne du compteur ne
doit pas couper le service.
"""

import logging
import time
from dataclasses import dataclass

from redis.asyncio import Redis

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Limit:
    """Nombre d'actions permises sur une fenetre, en secondes."""

    actions: int
    window: int

    @property
    def label(self) -> str:
        minutes = self.window // 60
        if minutes >= 1:
            return f"{self.actions} par {minutes} min"
        return f"{self.actions} par {self.window} s"


# Lancer une production coute cher ; lire ne coute presque rien.
PRODUCTION = Limit(actions=5, window=600)
PUBLICATION = Limit(actions=10, window=3600)
ECRITURE = Limit(actions=30, window=60)


@dataclass(frozen=True, slots=True)
class Verdict:
    """Resultat d'une demande : autorisee, et dans combien de temps sinon."""

    allowed: bool
    remaining: int
    retry_after: int


async def consume(redis: Redis, *, key: str, limit: Limit) -> Verdict:
    """Decompte une action pour cette cle.

    Fenetre glissante par ensemble ordonne : on retire ce qui est sorti de
    la fenetre, on compte, puis on ajoute. Plus juste qu'un compteur par
    tranche fixe, qui laisse passer deux fois la limite a cheval sur deux
    tranches.
    """
    now = time.time()
    floor = now - limit.window
    bucket = f"ratelimit:{key}"

    try:
        pipe = redis.pipeline()
        pipe.zremrangebyscore(bucket, 0, floor)
        pipe.zcard(bucket)
        pipe.zadd(bucket, {f"{now}": now})
        pipe.expire(bucket, limit.window)
        results = await pipe.execute()
    except Exception:  # noqa: BLE001 - une panne du compteur ne coupe pas le service
        logger.warning("Compteur de debit indisponible ; la demande passe.", exc_info=True)
        return Verdict(allowed=True, remaining=limit.actions, retry_after=0)

    used = int(results[1])
    if used >= limit.actions:
        # On vient d'ajouter la demande refusee : on la retire pour ne pas
        # punir deux fois l'appelant.
        try:
            await redis.zremrangebyscore(bucket, now, now)
        except Exception:  # noqa: BLE001
            logger.debug("Retrait de la demande refusee impossible.", exc_info=True)
        oldest = await _oldest(redis, bucket)
        wait = int(limit.window - (now - oldest)) + 1 if oldest else limit.window
        return Verdict(allowed=False, remaining=0, retry_after=max(1, wait))

    return Verdict(allowed=True, remaining=limit.actions - used - 1, retry_after=0)


async def _oldest(redis: Redis, bucket: str) -> float:
    try:
        entries = await redis.zrange(bucket, 0, 0, withscores=True)
    except Exception:  # noqa: BLE001
        return 0.0
    return float(entries[0][1]) if entries else 0.0
