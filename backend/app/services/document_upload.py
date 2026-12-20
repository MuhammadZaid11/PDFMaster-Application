"""PDF upload validation and orchestration service (FR-005, FR-006, SEC-006)."""

import logging
import re
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import PurePosixPath, PureWindowsPath
from uuid import uuid4

from fastapi import UploadFile, status

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.documents import DocumentMetadataRepository, DocumentRecord
from app.schemas.documents import DocumentUploadResponse
from app.services.storage import (
    EmptyUploadError,
    FileTooLargeError,
    InvalidPdfSignatureError,
    StorageBackend,
)

logger = logging.getLogger(__name__)

ALLOWED_PDF_MIME_TYPES = frozenset({"application/pdf"})
MAX_DISPLAY_FILENAME_LENGTH = 255
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


def sanitize_display_filename(raw_filename: str | None) -> str:
    """Extract a safe display basename without path separators or control characters.

    This value is strictly for metadata display; it is NEVER used as a storage path.
    """
    if not raw_filename:
        raise AppError(
            code="INVALID_FILENAME",
            message="A PDF filename is required.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    cleaned = _CONTROL_CHARS_RE.sub("", raw_filename).strip()
    # Strip both POSIX and Windows directory components to prevent traversal artifacts.
    basename = PureWindowsPath(PurePosixPath(cleaned).name).name.strip()

    if not basename or basename in (".", ".."):
        raise AppError(
            code="INVALID_FILENAME",
            message="The provided filename is invalid.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if len(basename) > MAX_DISPLAY_FILENAME_LENGTH:
        suffix = ".pdf" if basename.lower().endswith(".pdf") else ""
        stem_len = MAX_DISPLAY_FILENAME_LENGTH - len(suffix)
        basename = f"{basename[:stem_len]}{suffix}"

    return basename


def validate_pdf_extension(filename: str) -> None:
    """Require a .pdf file extension (case-insensitive)."""
    if not filename.lower().endswith(".pdf"):
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message="Only PDF files (.pdf) are allowed.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )


def validate_mime_type(content_type: str | None) -> None:
    """Validate the declared MIME type (never trusted alone; %PDF- header is also checked)."""
    declared = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
    if declared not in ALLOWED_PDF_MIME_TYPES:
        raise AppError(
            code="UNSUPPORTED_MEDIA_TYPE",
            message="Invalid content type. Expected application/pdf.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )


async def _iter_upload_chunks(upload_file: UploadFile, chunk_size: int) -> AsyncIterator[bytes]:
    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            break
        yield chunk


async def upload_pdf_document(
    upload_file: UploadFile,
    *,
    storage: StorageBackend,
    repository: DocumentMetadataRepository,
    settings: Settings,
) -> DocumentUploadResponse:
    """Validate and safely store an uploaded PDF file using a server-generated UUID."""
    safe_filename = sanitize_display_filename(upload_file.filename)
    validate_pdf_extension(safe_filename)
    validate_mime_type(upload_file.content_type)

    document_id = str(uuid4())

    try:
        stored = await storage.save_pdf_stream(
            document_id=document_id,
            chunks=_iter_upload_chunks(upload_file, settings.upload_chunk_size_bytes),
            max_size_bytes=settings.max_upload_size_bytes,
        )
    except EmptyUploadError as exc:
        raise AppError(
            code="EMPTY_FILE",
            message="The uploaded file is empty.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    except InvalidPdfSignatureError as exc:
        raise AppError(
            code="INVALID_PDF_SIGNATURE",
            message="The uploaded file is not a valid PDF document.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        ) from exc
    except FileTooLargeError as exc:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"File exceeds the maximum allowed upload size of {settings.max_upload_size_mb} MB.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        ) from exc
    except OSError as exc:
        logger.exception("Storage failure while saving document %s: %s", document_id, exc)
        raise AppError(
            code="STORAGE_ERROR",
            message="Unable to store the uploaded file at this time.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc
    finally:
        await upload_file.close()

    created_at = datetime.now(timezone.utc)
    record = DocumentRecord.create(
        document_id=document_id,
        original_filename=safe_filename,
        storage_key=stored.storage_key,
        file_size=stored.file_size,
        sha256_checksum=stored.sha256_checksum,
        content_type="application/pdf",
        upload_status="uploaded",
        created_at=created_at,
    )

    try:
        repository.save(record)
    except OSError as exc:
        # Roll back the binary so failed metadata commits do not leave orphaned PDFs.
        storage.delete_file(stored.storage_key)
        logger.exception("Metadata save failure for document %s: %s", document_id, exc)
        raise AppError(
            code="STORAGE_ERROR",
            message="Unable to save document metadata at this time.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    logger.info(
        "Stored PDF upload document_id=%s size_bytes=%d sha256=%s",
        document_id,
        stored.file_size,
        stored.sha256_checksum[:12],
    )

    return DocumentUploadResponse(
        document_id=document_id,
        original_filename=safe_filename,
        file_size=stored.file_size,
        content_type="application/pdf",
        upload_status="uploaded",
        created_at=created_at,
    )
