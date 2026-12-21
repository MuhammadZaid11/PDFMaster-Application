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


class TextEditOperationIn(BaseModel):
    """One overlay text edit in PDF points, measured from the bottom-left corner."""

    page: int = Field(ge=1, description="1-based page number in the current version.")
    text: str = Field(description="Text to draw. Optional line breaks are supported.")
    x: float = Field(description="Left edge in PDF points from the page's left side.")
    y: float = Field(description="Baseline in PDF points from the page's bottom side.")
    font_size: float = Field(default=12, description="Helvetica font size in PDF points.")
    color: str = Field(default="#111827", description="Hex text color, e.g. #111827.")
    max_width: float = Field(default=320, description="Wrap and cover width in PDF points.")
    cover: bool = Field(default=True, description="Cover the region with white before drawing.")


class TextEditsRequest(BaseModel):
    """Overlay text plan. Existing bytes stay intact until a new version is committed."""

    operations: list[TextEditOperationIn] = Field(min_length=1, max_length=100)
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


# Distinct name for the text-edit API while sharing the accepted-job shape.
TextEditsAccepted = PageOperationsAccepted
