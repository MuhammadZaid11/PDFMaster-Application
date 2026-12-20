"""Top-level API router aggregating versioned endpoints."""

from fastapi import APIRouter

from app.api.v1 import documents, health, jobs

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(documents.router)
api_router.include_router(jobs.router)
