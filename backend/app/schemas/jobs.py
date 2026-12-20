"""Pydantic schemas for async job submission and status polling."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]


class PageOperationItemIn(BaseModel):
    """One source page in the final order, with its clockwise rotation.

    Repeating a `source_page` later in the list creates an independent copy.
    """

    source_page: int = Field(ge=1, description="1-based page number in the current version.")
    rotation: Literal[0, 90, 180, 270] = Field(
        default=0,
        description="Clockwise rotation in degrees applied to this source page.",
    )


class PageOperationsRequest(BaseModel):
    """Ordered page plan. Omitted pages are deleted; repeated pages are duplicated."""

    operations: list[PageOperationItemIn] = Field(min_length=1, max_length=1000)
    expected_base_version_id: str | None = Field(
        default=None,
        description="Optional optimistic-concurrency guard for the current version.",
    )


class PageOperationsAccepted(BaseModel):
    """202 response confirming a real job was persisted and dispatched."""

    document_id: str
    job_id: str
    status: JobStatus
    queue_name: str
    created_at: str


class JobStatusResponse(BaseModel):
    """Safe job status payload suitable for frontend polling."""

    job_id: str
    document_id: str
    job_type: str
    status: JobStatus
    progress_pct: int = Field(ge=0, le=100)
    attempts: int
    error_code: str | None = None
    error_message: str | None = None
    result: dict[str, Any] | None = None
    celery_task_id: str | None = None
    cancel_requested_at: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class JobCancelResponse(BaseModel):
    """Response to a cooperative cancellation request."""

    job_id: str
    status: JobStatus
    cancel_requested_at: str | None = None


class HealthWorkerResponse(BaseModel):
    """Optional worker/queue health summary for operational checks."""

    queue: str
    broker_configured: bool
    worker_task: str = "pdfmaster.process_page_ops"
    checked_at: datetime
