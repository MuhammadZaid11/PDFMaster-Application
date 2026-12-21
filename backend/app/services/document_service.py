"""Document CRUD orchestration (ENT-04 / ENT-05, API-032..API-034).

Deletes are soft: metadata is marked `deleted_at` and the immutable PDF/versions
remain on disk until a future retention job. Active reads and page operations
ignore soft-deleted documents; restore reverses the marker without touching bytes.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.documents import (
    CorruptedMetadataError,
    DocumentMetadataRepository,
    DocumentRecord,
    JsonFileDocumentRepository,
)
from app.repositories.versions import (
    CorruptedVersionError,
    DocumentVersionRepository,
    JsonFileDocumentVersionRepository,
)
from app.services.document_upload import sanitize_display_filename

logger = logging.getLogger(__name__)

MAX_DESCRIPTION_LENGTH = 1000


@dataclass(frozen=True)
class DocumentView:
    """Safe document summary/detail payload for clients."""

    document_id: str
    title: str
    original_filename: str
    description: str | None
    file_size: int
    content_type: str
    upload_status: str
    page_count: int | None
    version_number: int
    is_starred: bool
    is_trashed: bool
    created_at: str
    updated_at: str
    deleted_at: str | None


class DocumentService:
    """Application service shared by CRUD routes and job orchestration."""

    def __init__(
        self,
        *,
        document_repository: DocumentMetadataRepository,
        version_repository: DocumentVersionRepository,
    ) -> None:
        self._documents = document_repository
        self._versions = version_repository

    def list_documents(self, *, include_deleted: bool = False) -> list[DocumentView]:
        """Return active documents newest-first, or all documents for trash views."""
        try:
            records = self._documents.list_all()
            views = [self._build_view(record) for record in records]
        except CorruptedMetadataError as exc:
            raise self._corrupted_error(exc) from exc

        if not include_deleted:
            views = [view for view in views if not view.is_trashed]
        return sorted(views, key=lambda view: view.updated_at, reverse=True)

    def get_document(self, document_id: str) -> DocumentView:
        """Return one active document detail."""
        return self._build_view(self._require_record(document_id, allow_deleted=False))

    def update_document(
        self,
        document_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        is_starred: bool | None = None,
        clear_description: bool = False,
    ) -> DocumentView:
        """Update mutable display metadata. PDF bytes are never changed."""
        record = self._require_record(document_id, allow_deleted=False)
        updates: dict[str, Any] = {"updated_at": utc_now_iso()}

        if title is not None:
            updates["title"] = self._sanitize_title(title)
        if clear_description:
            updates["description"] = None
        elif description is not None:
            clean_description = description.strip()
            if len(clean_description) > MAX_DESCRIPTION_LENGTH:
                raise AppError(
                    code="DESCRIPTION_TOO_LONG",
                    message=f"Description must be at most {MAX_DESCRIPTION_LENGTH} characters.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            updates["description"] = clean_description or None
        if is_starred is not None:
            updates["is_starred"] = bool(is_starred)

        updated = replace(record, **updates)
        self._save(updated)
        return self._build_view(updated)

    def delete_document(self, document_id: str) -> DocumentView:
        """Soft-delete a document so it disappears from active CRUD/read paths."""
        record = self._require_record(document_id, allow_deleted=True)
        if record.deleted_at:
            return self._build_view(record)

        now = utc_now_iso()
        deleted = replace(record, deleted_at=now, updated_at=now)
        self._save(deleted)
        logger.info("Soft-deleted document_id=%s", record.document_id)
        return self._build_view(deleted)

    def restore_document(self, document_id: str) -> DocumentView:
        """Restore a soft-deleted document without modifying its PDF bytes."""
        record = self._require_record(document_id, allow_deleted=True)
        if not record.deleted_at:
            return self._build_view(record)

        restored = replace(
            record,
            deleted_at=None,
            updated_at=utc_now_iso(),
        )
        self._save(restored)
        logger.info("Restored document_id=%s", record.document_id)
        return self._build_view(restored)

    def is_active(self, document_id: str) -> bool:
        """Return True only for an existing, non-deleted document."""
        try:
            record = self._documents.get_by_id(str(UUID(document_id)))
        except (CorruptedMetadataError, TypeError, ValueError):
            return False
        return record is not None and not record.deleted_at

    # ------------------------------ Helpers ------------------------------

    @staticmethod
    def _sanitize_title(title: str) -> str:
        """Validate a display title; path-like values are rejected, not silently truncated."""
        if "/" in title or "\\" in title:
            raise AppError(
                code="INVALID_FILENAME",
                message="The title must not contain path separators.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return sanitize_display_filename(title)

    def _build_view(self, record: DocumentRecord) -> DocumentView:
        latest = None
        try:
            latest = self._versions.get_latest(record.document_id)
        except CorruptedVersionError as exc:
            raise self._corrupted_error(exc) from exc

        return DocumentView(
            document_id=record.document_id,
            title=record.title or record.original_filename,
            original_filename=record.original_filename,
            description=record.description,
            file_size=record.file_size,
            content_type=record.content_type,
            upload_status=record.upload_status,
            page_count=latest.page_count if latest else None,
            version_number=latest.version_number if latest else 1,
            is_starred=bool(record.is_starred),
            is_trashed=bool(record.deleted_at),
            created_at=record.created_at,
            updated_at=record.updated_at or record.created_at,
            deleted_at=record.deleted_at,
        )

    def _require_record(self, document_id: str, *, allow_deleted: bool) -> DocumentRecord:
        try:
            clean_id = str(UUID(str(document_id)))
        except (TypeError, ValueError) as exc:
            raise AppError(
                code="INVALID_DOCUMENT_ID",
                message="A valid document UUID is required.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

        try:
            record = self._documents.get_by_id(clean_id)
        except CorruptedMetadataError as exc:
            raise self._corrupted_error(exc) from exc
        if record is None or (record.deleted_at and not allow_deleted):
            raise AppError(
                code="DOCUMENT_NOT_FOUND",
                message="Document not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return record

    def _save(self, record: DocumentRecord) -> None:
        try:
            self._documents.save(record)
        except OSError as exc:
            logger.exception("Failed to save document metadata for %s", record.document_id)
            raise AppError(
                code="STORAGE_ERROR",
                message="Unable to save document changes at this time.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

    @staticmethod
    def _corrupted_error(exc: Exception) -> AppError:
        return AppError(
            code="CORRUPTED_DOCUMENT_FILE",
            message="The requested document could not be read safely.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


def utc_now_iso() -> str:
    """Return a timezone-aware UTC timestamp as ISO-8601 text."""
    return datetime.now(timezone.utc).isoformat()


def create_document_service(settings: Settings) -> DocumentService:
    """Build a DocumentService from configured local repositories."""
    return DocumentService(
        document_repository=JsonFileDocumentRepository(settings.resolved_upload_metadata_dir),
        version_repository=JsonFileDocumentVersionRepository(
            settings.resolved_version_metadata_dir
        ),
    )
