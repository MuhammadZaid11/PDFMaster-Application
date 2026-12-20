"""FastAPI dependency wiring for background job services."""

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.services.job_service import (
    JobDispatcher,
    JobService,
    create_job_service,
    dispatch_page_op_job,
)


def get_job_dispatcher() -> JobDispatcher:
    """Provide the Celery dispatcher (overrideable in tests/local eager runs)."""
    return dispatch_page_op_job


def get_job_service(
    settings: Settings = Depends(get_settings),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> JobService:
    """Provide a JobService wired to the active app settings."""
    return create_job_service(settings, dispatcher=dispatcher)
