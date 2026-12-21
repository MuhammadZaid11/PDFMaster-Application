"""Celery application for PDFMaster background jobs (ADR-002, §4.5).

Run a worker with:

    celery -A app.workers.celery_app:celery_app worker --loglevel=info --queues=pdf_ops,ocr
"""

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "pdfmaster",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_default_queue=settings.celery_queue_pdf_ops,
    task_routes={
        "pdfmaster.process_page_ops": {"queue": settings.celery_queue_pdf_ops},
        "pdfmaster.process_text_edits": {"queue": settings.celery_queue_pdf_ops},
    },
    task_acks_late=settings.celery_task_acks_late,
    task_reject_on_worker_lost=settings.celery_task_reject_on_worker_lost,
    worker_prefetch_multiplier=settings.celery_worker_prefetch_multiplier,
    worker_max_tasks_per_child=settings.celery_worker_max_tasks_per_child,
    task_soft_time_limit=settings.celery_pdf_soft_time_limit_seconds,
    task_time_limit=settings.celery_pdf_time_limit_seconds,
    task_default_retry_delay=settings.celery_task_default_retry_delay_seconds,
    task_max_retries=settings.celery_task_max_retries,
    result_expires=settings.celery_result_expires_seconds,
    broker_connection_timeout=2,
    broker_connection_retry=False,
    broker_connection_retry_on_startup=False,
    broker_connection_max_retries=0,
    broker_transport_options={
        "visibility_timeout": settings.celery_visibility_timeout_seconds,
        # Fail fast in the API request instead of hanging when Redis is down.
        "socket_connect_timeout": 2,
        "socket_timeout": 2,
        "retry_policy": {
            "max_retries": 0,
            "interval_start": 0,
            "interval_step": 0,
            "interval_max": 0,
        },
    },
    worker_send_task_events=True,
    task_send_sent_event=True,
)
