"""Pydantic schemas for PDF document uploads."""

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
