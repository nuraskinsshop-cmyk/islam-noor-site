from fastapi import APIRouter

from app.api.routes import (
    accounts,
    auth,
    health,
    job,
    media,
    projects,
    publication,
    script,
    sources,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(accounts.router)
api_router.include_router(projects.router)
api_router.include_router(job.router)
api_router.include_router(media.router)
api_router.include_router(publication.router)
api_router.include_router(script.router)
api_router.include_router(sources.router)
