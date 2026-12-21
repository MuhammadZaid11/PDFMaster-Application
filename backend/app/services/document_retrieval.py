"""PDF retrieval service using trusted server-side metadata (FR-024, SEC-006, SEC-020)."""

import logging
import re
from dataclasses import dataclass
from urllib.parse import quote
from uuid import UUID

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.documents import CorruptedMetadataError, DocumentMetadataRepository
from app.repositories.versions import CorruptedVersionError, DocumentVersionRepository
from app.services.storage import (
    CorruptedStoredFileError,
    OpenedPdfStream,
    StorageBackend,
    StoredFileNotFoundError,
)

logger = logging.getLogger(__name__)

_HEADER_UNSAFE_RE = re.compile(r'[\x00-\x1f\x7f"\\]+')


@dataclass(frozen=True)
class RetrievedPdfContent:
    """Verified PDF stream and safe HTTP response metadata."""

    stream: OpenedPdfStream
    content_disposition: str
    content_type: str = "application/pdf"


def build_inline_content_disposition(filename: str) -> str:
    """Build an injection-safe inline Content-Disposition header (RFC 6266 / RFC 5987)."""
    cleaned = _HEADER_UNSAFE_RE.sub("_", filename).strip() or "document.pdf"
    ascii_fallback = cleaned.encode("ascii", errors="ignore").decode("ascii").strip() or "document.pdf"
    if ascii_fallback != cleaned:
        encoded = quote(cleaned, safe="")
        return f'inline; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'
    return f'inline; filename="{ascii_fallback}"'


def retrieve_pdf_content(
    document_id: UUID,
    *,
    repository: DocumentMetadataRepository,
    storage: StorageBackend,
    settings: Settings,
    version_repository: DocumentVersionRepository | None = None,
    version_storage: StorageBackend | None = None,
) -> RetrievedPdfContent:
    """Look up metadata and stream the latest committed PDF version.

    The original upload is retained untouched. Once a background job commits a
    new version, the stable document UUID resolves to that immutable version.
    """
    doc_id = str(document_id)

    try:
        record = repository.get_by_id(doc_id)
    except CorruptedMetadataError as exc:
        logger.error("Corrupted metadata for document_id=%s: %s", doc_id, exc)
        raise AppError(
            code="CORRUPTED_DOCUMENT_FILE",
            message="The requested document could not be read safely.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    if record is None or record.deleted_at:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    latest_version = None
    if version_repository is not None:
        try:
            latest_version = version_repository.get_latest(doc_id)
        except CorruptedVersionError as exc:
            logger.error("Corrupted version metadata for document_id=%s: %s", doc_id, exc)
            raise AppError(
                code="CORRUPTED_DOCUMENT_FILE",
                message="The requested document could not be read safely.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

    if latest_version is not None:
        active_storage = version_storage or storage
        storage_key = latest_version.storage_key
        expected_size = latest_version.file_size
    else:
        active_storage = storage
        storage_key = record.storage_key
        expected_size = record.file_size

    try:
        stream = active_storage.open_pdf_stream(
            storage_key,
            expected_size=expected_size,
            chunk_size=settings.upload_chunk_size_bytes,
        )
    except StoredFileNotFoundError as exc:
        logger.error("Missing stored file for document_id=%s", doc_id)
        raise AppError(
            code="DOCUMENT_FILE_MISSING",
            message="The document file is no longer available.",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc
    except (CorruptedStoredFileError, ValueError) as exc:
        logger.error("Corrupted or invalid stored file for document_id=%s: %s", doc_id, exc)
        raise AppError(
            code="CORRUPTED_DOCUMENT_FILE",
            message="The requested document could not be read safely.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc
    except OSError as exc:
        logger.exception("Storage read failure for document_id=%s: %s", doc_id, exc)
        raise AppError(
            code="STORAGE_ERROR",
            message="Unable to retrieve the requested document at this time.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    return RetrievedPdfContent(
        stream=stream,
        content_disposition=build_inline_content_disposition(record.original_filename),
    )
