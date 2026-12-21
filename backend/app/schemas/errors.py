"""Standard JSON error envelope schema matching ARCHITECTURE.md §6."""

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    active_job_id: str | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
