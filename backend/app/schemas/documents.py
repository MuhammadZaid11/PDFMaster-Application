"""Pydantic schemas for PDF document CRUD operations."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DocumentUploadResponse(BaseModel):
    """Structured metadata returned after a successful PDF upload.

    Intentionally excludes internal storage keys and filesystem paths (SEC-006).
    """

    document_id: str = Field(description="Server-generated UUID identifying the uploaded document.")
    original_filename: str = Field(description="Sanitized display filename (never used as a path).")
    file_size: int = Field(ge=1, description="Uploaded PDF size in bytes.")
    content_type: Literal["application/pdf"] = "application/pdf"
    upload_status: Literal["uploaded"] = "uploaded"
    created_at: datetime = Field(description="UTC timestamp when the upload completed.")


class DocumentResponse(BaseModel):
    """Safe document detail/list payload. Never exposes storage paths or checksums."""

    document_id: str
    title: str
    original_filename: str
    description: str | None = None
    file_size: int = Field(ge=1)
    content_type: Literal["application/pdf"] = "application/pdf"
    upload_status: str
    page_count: int | None = None
    version_number: int = Field(ge=1)
    is_starred: bool = False
    is_trashed: bool = False
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None


class DocumentUpdateRequest(BaseModel):
    """Mutable display metadata. PDF bytes and storage keys cannot be changed here."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    # Length is enforced by DocumentService so clients receive a specific error code.
    description: str | None = None
    is_starred: bool | None = None
