"""Async job endpoints: API-031 page operations and API-035 status/cancel.

SECURITY WARNING: authentication, workspace RBAC (API-014/API-020), and rate
limiting (SEC-005) are still not implemented. This is a local/dev-safe contract,
not a public-internet production endpoint.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status

from app.api.deps import get_job_service
from app.schemas.jobs import (
    JobCancelResponse,
    JobStatusResponse,
    PageOperationsAccepted,
    PageOperationsRequest,
    TextEditsAccepted,
    TextEditsRequest,
)
from app.services.job_service import JobService

router = APIRouter(tags=["Jobs"])


@router.post(
    "/documents/{document_id}/page-ops",
    response_model=PageOperationsAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue page reorder/rotate/delete/duplicate as an async job (API-031)",
    description=(
        "Validates an ordered page plan, persists a job, and dispatches it to the "
        "Celery `pdf_ops` queue. The source PDF is never overwritten; on success a "
        "new immutable version is committed and the document UUID resolves to it. "
        "Replaying the same `Idempotency-Key` returns the existing job."
    ),
    responses={
        404: {"description": "Document not found"},
        409: {"description": "Active job exists, version conflict, or idempotency reuse"},
        422: {"description": "Invalid page plan"},
        503: {"description": "Celery broker unavailable"},
    },
)
def submit_page_operations(
    document_id: UUID,
    payload: PageOperationsRequest,
    request: Request,
    service: JobService = Depends(get_job_service),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> PageOperationsAccepted:
    """Persist and dispatch a page-operation job for an existing document."""
    job = service.enqueue_page_ops(
        str(document_id),
        operations=[item.model_dump() for item in payload.operations],
        expected_base_version_id=payload.expected_base_version_id,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
    )
    return PageOperationsAccepted(
        document_id=job.document_id,
        job_id=job.job_id,
        status=job.status,
        queue_name=job.queue_name,
        created_at=job.created_at,
    )


@router.post(
    "/documents/{document_id}/text-edit",
    response_model=TextEditsAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue overlay text edits as an async job",
    description=(
        "Validates an overlay text plan, persists a job, and dispatches it to the "
        "Celery `pdf_ops` queue. The source PDF is never overwritten; on success a "
        "new immutable version is committed. Replaying the same `Idempotency-Key` "
        "returns the existing job."
    ),
    responses={
        404: {"description": "Document not found"},
        409: {"description": "Active job exists, version conflict, or idempotency reuse"},
        422: {"description": "Invalid text edit plan"},
        503: {"description": "Celery broker unavailable"},
    },
)
def submit_text_edits(
    document_id: UUID,
    payload: TextEditsRequest,
    request: Request,
    service: JobService = Depends(get_job_service),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> TextEditsAccepted:
    """Persist and dispatch a text-edit job for an existing document."""
    job = service.enqueue_text_edits(
        str(document_id),
        operations=[item.model_dump() for item in payload.operations],
        mode=payload.mode,
        expected_base_version_id=payload.expected_base_version_id,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
    )
    return TextEditsAccepted(
        document_id=job.document_id,
        job_id=job.job_id,
        status=job.status,
        queue_name=job.queue_name,
        created_at=job.created_at,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    summary="Poll async job status and progress (API-035)",
)
def get_job_status(
    job_id: UUID,
    service: JobService = Depends(get_job_service),
) -> JobStatusResponse:
    """Return safe status, progress, errors, and result metadata for one job."""
    job = service.get_job(str(job_id))
    return JobStatusResponse(
        job_id=job.job_id,
        document_id=job.document_id,
        job_type=job.job_type,
        status=job.status,
        progress_pct=job.progress_pct,
        attempts=job.attempts,
        error_code=job.error_code,
        error_message=job.error_message,
        result=job.result_json,
        celery_task_id=job.celery_task_id,
        cancel_requested_at=job.cancel_requested_at,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=JobCancelResponse,
    summary="Request cooperative cancellation of an async job (API-035)",
)
def cancel_job(
    job_id: UUID,
    service: JobService = Depends(get_job_service),
) -> JobCancelResponse:
    """Cancel a queued job or flag a running job for cooperative cancellation."""
    job = service.cancel_job(str(job_id))
    return JobCancelResponse(
        job_id=job.job_id,
        status=job.status,
        cancel_requested_at=job.cancel_requested_at,
    )
