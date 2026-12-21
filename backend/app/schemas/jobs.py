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
    """One text edit. Overlay uses x/y; in-place uses `find` to locate source text."""

    page: int = Field(ge=1, description="1-based page number in the current version.")
    text: str = Field(description="New text to draw or substitute.")
    x: float | None = Field(default=None, description="Overlay left edge in PDF points.")
    y: float | None = Field(default=None, description="Overlay baseline in PDF points.")
    find: str | None = Field(default=None, description="Exact existing text to replace in place.")
    occurrence: int = Field(default=1, ge=1, description="Which matching occurrence to replace.")
    replace_all: bool = Field(default=False, description="Replace every exact match on the page.")
    font_size: float | None = Field(default=None, description="Font size in PDF points.")
    color: str | None = Field(default=None, description="Hex text color, e.g. #111827.")
    font_family: Literal["Helvetica", "Times", "Courier"] | None = Field(
        default=None,
        description="Built-in PDF font family. In-place mode requires a plain built-in source font.",
    )
    bold: bool | None = Field(default=None, description="Bold style; omit to keep the original.")
    italic: bool | None = Field(default=None, description="Italic style; omit to keep the original.")
    align: Literal["left", "center", "right"] | None = Field(
        default=None,
        description="Text alignment inside its region. Omit to keep the original in in-place mode.",
    )
    max_width: float | None = Field(default=None, description="Overlay wrap/cover width in points.")
    cover: bool | None = Field(
        default=None,
        description="Overlay only: cover the target region before drawing.",
    )
    cover_color: str | None = Field(
        default=None,
        description="Overlay only: hex fill color for the cover rectangle (default #FFFFFF).",
    )


class TextEditsRequest(BaseModel):
    """Text plan. The original upload is never overwritten; a new version is committed."""

    mode: Literal["overlay", "inplace"] = Field(
        default="overlay",
        description="Overlay draws on top; inplace rewrites matched text operators.",
    )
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
