"""Async job orchestration for page operations (MOD-07, API-031/API-035).

The API validates and enqueues; Celery workers do the heavy PDF work. The
source upload is never overwritten: successful jobs commit a new immutable
version and the stable document UUID then resolves to that version.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import UUID, uuid4

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.documents import (
    CorruptedMetadataError,
    DocumentMetadataRepository,
)
from app.repositories.jobs import JobRecord, JobRepository
from app.repositories.versions import (
    CorruptedVersionError,
    DocumentVersionRecord,
    DocumentVersionRepository,
)
from app.services.pdf_engine import (
    PdfEngineError,
    apply_page_operations,
    read_page_count,
    validate_page_operations,
)
from app.services.storage import (
    CorruptedStoredFileError,
    EmptyUploadError,
    FileTooLargeError,
    InvalidPdfSignatureError,
    LocalStorageBackend,
    OpenedPdfStream,
    StorageBackend,
    StoredFileNotFoundError,
)

logger = logging.getLogger(__name__)

TERMINAL_JOB_STATUSES = frozenset({"succeeded", "failed", "cancelled"})


def utc_now_iso() -> str:
    """Return a timezone-aware UTC timestamp as ISO-8601 text."""
    return datetime.now(timezone.utc).isoformat()


class JobDispatcher(Protocol):
    """Callable that hands a queued job to Celery."""

    def __call__(self, job_id: str, *, queue_name: str) -> str:
        """Return the broker task id."""
        ...


def _ensure_broker_reachable() -> None:
    """Preflight Redis so a dead broker returns 503 quickly instead of hanging."""
    from redis import Redis

    from app.core.config import get_settings

    settings = get_settings()
    client = Redis.from_url(
        settings.celery_broker_url,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    try:
        if not client.ping():
            raise ConnectionError("Redis broker did not respond.")
    finally:
        client.close()


def dispatch_page_op_job(job_id: str, *, queue_name: str) -> str:
    """Send a page-op job to the Celery pdf_ops queue (real broker required)."""
    from app.workers.celery_app import celery_app

    _ensure_broker_reachable()
    result = celery_app.send_task(
        "pdfmaster.process_page_ops",
        kwargs={"job_id": job_id},
        queue=queue_name,
    )
    return str(result.id)


class JobService:
    """Domain service shared by FastAPI routes and Celery workers."""

    def __init__(
        self,
        settings: Settings,
        *,
        document_repository: DocumentMetadataRepository,
        job_repository: JobRepository,
        version_repository: DocumentVersionRepository,
        source_storage: StorageBackend,
        version_storage: StorageBackend,
        dispatcher: JobDispatcher = dispatch_page_op_job,
    ) -> None:
        self._settings = settings
        self._documents = document_repository
        self._jobs = job_repository
        self._versions = version_repository
        self._source_storage = source_storage
        self._version_storage = version_storage
        self._dispatcher = dispatcher

    # ----------------------------- API side -----------------------------

    def enqueue_page_ops(
        self,
        document_id: str,
        *,
        operations: Any,
        expected_base_version_id: str | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
    ) -> JobRecord:
        """Validate a page plan, persist a queued job, and dispatch it to Celery."""
        clean_id = self._require_uuid(document_id, code="INVALID_DOCUMENT_ID")

        try:
            document = self._documents.get_by_id(clean_id)
        except CorruptedMetadataError as exc:
            raise AppError(
                code="CORRUPTED_DOCUMENT_FILE",
                message="The requested document could not be read safely.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc
        if document is None or document.deleted_at:
            raise AppError(
                code="DOCUMENT_NOT_FOUND",
                message="Document not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if idempotency_key:
            existing = self._jobs.find_by_idempotency_key(idempotency_key)
            if existing is not None:
                if existing.document_id != clean_id:
                    raise AppError(
                        code="IDEMPOTENCY_KEY_REUSE",
                        message="This idempotency key belongs to a different document.",
                        status_code=status.HTTP_409_CONFLICT,
                    )
                return existing

        active = self._jobs.find_active_for_document(clean_id, job_type="page_op")
        if active is not None:
            raise AppError(
                code="ACTIVE_JOB_EXISTS",
                message="Another page operation is already running for this document.",
                status_code=status.HTTP_409_CONFLICT,
            )

        latest = self._get_latest_version(clean_id)
        baseline_id = latest.version_id if latest else clean_id
        if expected_base_version_id and str(expected_base_version_id) != baseline_id:
            raise AppError(
                code="VERSION_CONFLICT",
                message="The document changed since this page plan was created. Reload and retry.",
                status_code=status.HTTP_409_CONFLICT,
            )

        source_bytes = self._read_pdf_bytes(
            self._version_storage if latest else self._source_storage,
            latest.storage_key if latest else document.storage_key,
            latest.file_size if latest else document.file_size,
        )
        try:
            validated_operations = [
                dict(item)
                for item in validate_page_operations(
                    operations,
                    read_page_count(source_bytes),
                    self._settings.max_job_pages,
                )
            ]
        except PdfEngineError as exc:
            raise AppError(
                code=exc.code,
                message=exc.message,
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

        job = JobRecord.create(
            document_id=clean_id,
            job_type="page_op",
            queue_name=self._settings.celery_queue_pdf_ops,
            params_json={
                "operations": validated_operations,
                "expected_base_version_id": expected_base_version_id,
            },
            idempotency_key=idempotency_key,
            request_id=request_id,
            created_at=utc_now_iso(),
            max_attempts=self._settings.celery_task_max_retries,
        )
        self._jobs.save(job)

        try:
            task_id = self._dispatcher(job.job_id, queue_name=job.queue_name)
        except Exception as exc:  # noqa: BLE001 - broker failures must be honest
            logger.error("Failed to dispatch page-op job %s: %s", job.job_id, type(exc).__name__)
            failed = replace(
                job,
                status="failed",
                error_code="JOB_DISPATCH_FAILED",
                error_message="The background worker is unavailable. Please retry.",
                finished_at=utc_now_iso(),
            )
            self._jobs.save(failed)
            raise AppError(
                code="JOB_DISPATCH_FAILED",
                message="The background worker is unavailable. Please retry.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        # The dispatcher may process synchronously in dev/tests, so reload the
        # latest state before adding the Celery task id.
        current = self._jobs.get_by_id(job.job_id) or job
        dispatched = replace(current, celery_task_id=task_id)
        self._jobs.save(dispatched)
        return dispatched

    def get_job(self, job_id: str) -> JobRecord:
        """Return a job by UUID for status polling."""
        clean_id = self._require_uuid(job_id, code="INVALID_JOB_ID")
        job = self._jobs.get_by_id(clean_id)
        if job is None:
            raise AppError(
                code="JOB_NOT_FOUND",
                message="Job not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return job

    def cancel_job(self, job_id: str) -> JobRecord:
        """Cancel a queued job immediately or request cooperative cancellation."""
        job = self.get_job(job_id)

        if job.status == "cancelled":
            return job
        if job.status in TERMINAL_JOB_STATUSES:
            raise AppError(
                code="JOB_ALREADY_FINISHED",
                message="This job has already finished and cannot be cancelled.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now_iso()
        if job.status == "queued":
            cancelled = replace(job, status="cancelled", finished_at=now)
        else:
            cancelled = replace(job, cancel_requested_at=job.cancel_requested_at or now)
        self._jobs.save(cancelled)
        return cancelled

    # ---------------------------- Worker side ----------------------------

    def process_page_ops(
        self,
        job_id: str,
        *,
        worker_id: str | None = None,
        heartbeat: Callable[[JobRecord], None] | None = None,
    ) -> dict[str, Any]:
        """Execute a queued page-op job and commit a new immutable version."""
        clean_id = self._require_uuid(job_id, code="INVALID_JOB_ID")
        job = self._jobs.get_by_id(clean_id)
        if job is None:
            logger.error("Worker received unknown job_id=%s", clean_id)
            return {"status": "skipped", "reason": "JOB_NOT_FOUND"}

        if job.status in TERMINAL_JOB_STATUSES:
            return {"status": "skipped", "reason": job.status}
        if job.status != "queued":
            return {"status": "skipped", "reason": "ALREADY_CLAIMED"}

        claimed = replace(
            job,
            status="running",
            attempts=job.attempts + 1,
            started_at=job.started_at or utc_now_iso(),
            heartbeat_at=utc_now_iso(),
            worker_id=worker_id,
        )
        self._jobs.save(claimed)
        self._beat(claimed, heartbeat)

        output_key: str | None = None
        try:
            self._ensure_not_cancelled(claimed.job_id)
            document = self._documents.get_by_id(claimed.document_id)
            if document is None or document.deleted_at:
                return self._mark_failed(claimed, "DOCUMENT_NOT_FOUND", "Document no longer exists.")

            latest = self._get_latest_version(claimed.document_id)
            expected = claimed.params_json.get("expected_base_version_id")
            baseline_id = latest.version_id if latest else claimed.document_id
            if expected and str(expected) != baseline_id:
                return self._mark_failed(
                    claimed,
                    "VERSION_CONFLICT",
                    "The document changed before this job could run.",
                )

            source_storage = self._version_storage if latest else self._source_storage
            source_key = latest.storage_key if latest else document.storage_key
            source_size = latest.file_size if latest else document.file_size
            source_bytes = self._read_pdf_bytes(source_storage, source_key, source_size)
            self._beat(claimed, heartbeat)

            self._ensure_not_cancelled(claimed.job_id)
            result = apply_page_operations(
                source_bytes,
                claimed.params_json.get("operations"),
                max_pages=self._settings.max_job_pages,
            )
            self._beat(claimed, heartbeat)

            self._ensure_not_cancelled(claimed.job_id)
            version_id = str(uuid4())
            stored = self._version_storage.save_pdf_bytes(
                version_id,
                result.output_bytes,
                max_size_bytes=self._settings.max_upload_size_bytes,
            )
            output_key = stored.storage_key

            version_number = latest.version_number + 1 if latest else 1
            version = DocumentVersionRecord.create(
                document_id=claimed.document_id,
                version_id=version_id,
                version_number=version_number,
                parent_version_id=latest.version_id if latest else None,
                storage_key=stored.storage_key,
                file_size=stored.file_size,
                sha256_checksum=stored.sha256_checksum,
                page_count=result.page_count,
                creation_reason="page_op",
                created_at=utc_now_iso(),
            )
            self._versions.save(version)
            output_key = None  # ownership transferred to the committed version record

            payload = {
                "document_id": claimed.document_id,
                "job_id": claimed.job_id,
                "version_id": version.version_id,
                "version_number": version.version_number,
                "parent_version_id": version.parent_version_id,
                "page_count": version.page_count,
                "is_likely_scanned": result.is_likely_scanned,
                "scanned_page_count": result.scanned_page_count,
            }
            succeeded = replace(
                claimed,
                status="succeeded",
                progress_pct=100,
                result_json=payload,
                heartbeat_at=utc_now_iso(),
                finished_at=utc_now_iso(),
            )
            self._jobs.save(succeeded)
            logger.info(
                "Page-op job %s committed version %s for document %s",
                claimed.job_id,
                version.version_id,
                claimed.document_id,
            )
            return payload
        except AppError as exc:
            return self._mark_failed(claimed, exc.code, exc.message)
        except PdfEngineError as exc:
            return self._mark_failed(claimed, exc.code, exc.message)
        except _JobCancelled:
            current = self._jobs.get_by_id(claimed.job_id)
            if current is not None and current.status != "cancelled":
                cancelled = replace(current, status="cancelled", finished_at=utc_now_iso())
                self._jobs.save(cancelled)
            return {"status": "cancelled", "job_id": claimed.job_id}
        except (
            CorruptedMetadataError,
            CorruptedVersionError,
            StoredFileNotFoundError,
            CorruptedStoredFileError,
            EmptyUploadError,
            InvalidPdfSignatureError,
            FileTooLargeError,
        ) as exc:
            return self._mark_failed(
                claimed,
                "STORAGE_ERROR",
                "A stored PDF could not be read or written safely.",
            )
        except OSError as exc:
            logger.exception("Storage failure in page-op job %s: %s", claimed.job_id, exc)
            return self._mark_failed(
                claimed,
                "STORAGE_ERROR",
                "A storage error prevented the page changes from being saved.",
            )
        except Exception as exc:  # noqa: BLE001 - never leak stack traces to job status
            logger.exception("Unexpected failure in page-op job %s: %s", claimed.job_id, exc)
            return self._mark_failed(
                claimed,
                "PAGE_OP_FAILED",
                "The page changes could not be completed.",
            )
        finally:
            if output_key:
                try:
                    self._version_storage.delete_file(output_key)
                except Exception:  # noqa: BLE001 - best-effort orphan cleanup
                    logger.warning("Could not clean orphaned version object %s", output_key)

    # ------------------------------ Helpers ------------------------------

    @staticmethod
    def _require_uuid(value: str, *, code: str) -> str:
        try:
            return str(UUID(str(value)))
        except (TypeError, ValueError) as exc:
            raise AppError(
                code=code,
                message="A valid UUID is required.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

    def _get_latest_version(self, document_id: str) -> DocumentVersionRecord | None:
        try:
            return self._versions.get_latest(document_id)
        except CorruptedVersionError as exc:
            logger.error("Corrupted version metadata for document %s: %s", document_id, exc)
            raise AppError(
                code="CORRUPTED_DOCUMENT_FILE",
                message="The requested document could not be read safely.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

    @staticmethod
    def _read_pdf_bytes(storage: StorageBackend, storage_key: str, expected_size: int) -> bytes:
        stream: OpenedPdfStream = storage.open_pdf_stream(
            storage_key,
            expected_size=expected_size,
        )
        return b"".join(stream.iter_chunks())

    def _ensure_not_cancelled(self, job_id: str) -> None:
        current = self._jobs.get_by_id(job_id)
        if current is not None and current.cancel_requested_at:
            cancelled = replace(
                current,
                status="cancelled",
                finished_at=utc_now_iso(),
            )
            self._jobs.save(cancelled)
            raise _JobCancelled

    def _beat(
        self,
        job: JobRecord,
        heartbeat: Callable[[JobRecord], None] | None,
    ) -> None:
        current = replace(job, heartbeat_at=utc_now_iso())
        self._jobs.save(current)
        if heartbeat is not None:
            heartbeat(current)

    def _mark_failed(self, job: JobRecord, code: str, message: str) -> dict[str, Any]:
        logger.error("Page-op job %s failed with %s", job.job_id, code)
        failed = replace(
            job,
            status="failed",
            error_code=code,
            error_message=message,
            heartbeat_at=utc_now_iso(),
            finished_at=utc_now_iso(),
        )
        self._jobs.save(failed)
        return {"status": "failed", "job_id": job.job_id, "error_code": code}


class _JobCancelled(Exception):
    """Internal signal used to stop between job stages."""


def create_job_service(
    settings: Settings,
    *,
    dispatcher: JobDispatcher | None = None,
) -> JobService:
    """Build a JobService from settings (used by both API and worker)."""
    from app.repositories.documents import JsonFileDocumentRepository
    from app.repositories.jobs import JsonFileJobRepository
    from app.repositories.versions import JsonFileDocumentVersionRepository

    return JobService(
        settings,
        document_repository=JsonFileDocumentRepository(settings.resolved_upload_metadata_dir),
        job_repository=JsonFileJobRepository(settings.resolved_job_storage_dir),
        version_repository=JsonFileDocumentVersionRepository(
            settings.resolved_version_metadata_dir
        ),
        source_storage=LocalStorageBackend(settings.upload_storage_dir),
        version_storage=LocalStorageBackend(settings.resolved_version_storage_dir),
        dispatcher=dispatcher or dispatch_page_op_job,
    )
