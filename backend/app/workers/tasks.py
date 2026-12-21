"""Celery task definitions for PDFMaster PDF jobs."""

import logging
from typing import Any

from celery import Task

from app.core.config import get_settings
from app.repositories.jobs import JobRecord
from app.services.job_service import create_job_service
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _publish_progress(task: Task, job: JobRecord) -> None:
    """Expose safe job progress to Celery result backends and monitoring tools."""
    task.update_state(
        state="PROGRESS",
        meta={
            "job_id": job.job_id,
            "status": job.status,
            "progress_pct": job.progress_pct,
        },
    )


@celery_app.task(bind=True, name="pdfmaster.process_page_ops")
def process_page_ops(task: Task, job_id: str) -> dict[str, Any]:
    """Apply a queued page-operation plan and commit a new document version."""
    settings = get_settings()
    service = create_job_service(settings)

    try:
        return service.process_page_ops(
            job_id,
            worker_id=str(task.request.id),
            heartbeat=lambda job: _publish_progress(task, job),
        )
    except Exception as exc:  # noqa: BLE001 - Celery needs a real failure signal
        logger.exception("Celery task failed for job %s: %s", job_id, exc)
        raise


@celery_app.task(bind=True, name="pdfmaster.process_text_edits")
def process_text_edits(task: Task, job_id: str) -> dict[str, Any]:
    """Apply a queued overlay text plan and commit a new document version."""
    settings = get_settings()
    service = create_job_service(settings)

    try:
        return service.process_text_edits(
            job_id,
            worker_id=str(task.request.id),
            heartbeat=lambda job: _publish_progress(task, job),
        )
    except Exception as exc:  # noqa: BLE001 - Celery needs a real failure signal
        logger.exception("Celery text-edit task failed for job %s: %s", job_id, exc)
        raise
