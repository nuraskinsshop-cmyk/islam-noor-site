from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings

settings = get_settings()


async def ping(ctx: dict[str, Any]) -> str:
    return "pong"


class WorkerSettings:
    functions = [ping]
    redis_settings = RedisSettings.from_dsn(str(settings.redis_url))
    max_jobs = 2
    job_timeout = settings.render_max_duration_seconds * 4
