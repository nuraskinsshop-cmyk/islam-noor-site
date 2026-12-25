"""Journaux structures.

Un journal sert a reconstituer ce qui s'est passe quand personne ne
regardait. Pour cela il faut qu'il soit lisible par une machine : une
ligne JSON par evenement, avec l'identifiant de requete qui relie entre
elles les lignes d'un meme appel.

En developpement, du JSON est penible a lire ; le format texte reste donc
le defaut hors production.
"""

import json
import logging
import sys
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from time import perf_counter
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

REQUEST_ID: ContextVar[str] = ContextVar("request_id", default="-")

# Champs deja portes par LogRecord : tout le reste est un ajout de l'appelant.
_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class JsonFormatter(logging.Formatter):
    """Une ligne JSON par evenement."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": REQUEST_ID.get(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure(*, structured: bool, level: str = "INFO") -> None:
    """Installe le format de journal pour tout le processus."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter()
        if structured
        else logging.Formatter("%(asctime)s %(levelname)-7s %(name)s %(message)s")
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Donne un identifiant a chaque requete et journalise son issue.

    L'identifiant revient au client dans l'en-tete `X-Request-ID` : quand
    quelqu'un signale une erreur, cet identifiant suffit a retrouver la
    trace complete.
    """

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id")
        request_id = incoming or uuid.uuid4().hex[:16]
        token = REQUEST_ID.set(request_id)
        started = perf_counter()
        logger = logging.getLogger("app.access")

        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "Requete en erreur",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round((perf_counter() - started) * 1000, 1),
                },
            )
            REQUEST_ID.reset(token)
            raise

        elapsed = round((perf_counter() - started) * 1000, 1)
        # Le flux d'evenements reste ouvert plusieurs minutes : le
        # journaliser comme une requete lente serait trompeur.
        if not request.url.path.endswith("/events"):
            logger.info(
                "Requete traitee",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": elapsed,
                },
            )
        response.headers["X-Request-ID"] = request_id
        REQUEST_ID.reset(token)
        return response
