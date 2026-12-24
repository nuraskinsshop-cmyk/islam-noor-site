from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import close_redis
from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import engine
from app.core.logging import RequestContextMiddleware, configure

settings = get_settings()

# JSON en production, texte lisible en developpement.
configure(structured=settings.is_production, level=settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_redis()
    await engine.dispose()


app = FastAPI(
    title="Noor Studio API",
    version="0.1.0",
    docs_url=None if settings.is_production else "/docs",
    lifespan=lifespan,
)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_prefix)
