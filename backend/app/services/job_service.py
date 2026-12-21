"""Async job orchestration for PDF mutations (MOD-07, API-031/API-035).

The API validates and enqueues; Celery workers do the heavy PDF work. The
source upload is never overwritten: successful jobs commit a new immutable
version and the stable document UUID then resolves to that version.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import UUID, uuid4

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.documents import (
    CorruptedMetadataError,
    DocumentMetadataRepository,
    DocumentRecord,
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
    inspect_pdf,
    read_page_count,
    validate_page_operations,
)
from app.services.pdf_inplace_text_engine import (
    apply_inplace_operations,
    validate_inplace_operations,
)
from app.services.pdf_text_engine import apply_text_operations, validate_text_operations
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

JOB_TYPE_PAGE_OP = "page_op"
JOB_TYPE_TEXT_EDIT = "text_replace"
TASK_BY_JOB_TYPE = {
    JOB_TYPE_PAGE_OP: "pdfmaster.process_page_ops",
    JOB_TYPE_TEXT_EDIT: "pdfmaster.process_text_edits",
}
JOB_FAILURE_CODE_BY_TYPE = {
    JOB_TYPE_PAGE_OP: "PAGE_OP_FAILED",
    JOB_TYPE_TEXT_EDIT: "TEXT_EDIT_FAILED",
}


@dataclass(frozen=True)
class _Baseline:
    """Trusted source bytes and version identity shared by API and worker stages."""

    document: DocumentRecord
    latest: DocumentVersionRecord | None
    source_bytes: bytes
    version_id: str


@dataclass(frozen=True)
class _AppliedMutation:
    """Fresh PDF bytes plus safe result metadata from an engine adapter."""

    output_bytes: bytes
    page_count: int
    applied_operations: int
    result_extras: dict[str, Any]


def utc_now_iso() -> str:
    """Return a timezone-aware UTC timestamp as ISO-8601 text."""
    return datetime.now(timezone.utc).isoformat()


def _parse_timestamp(value: str | None) -> datetime | None:
    """Parse a stored ISO timestamp, treating malformed values as unknown."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class JobDispatcher(Protocol):
    """Callable that hands a queued job to the correct Celery task."""

    def __call__(self, job_id: str, *, queue_name: str, task_name: str) -> str:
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


def dispatch_job(job_id: str, *, queue_name: str, task_name: str) -> str:
    """Send a queued job to its Celery task (real broker required)."""
    from app.workers.celery_app import celery_app

    _ensure_broker_reachable()
    result = celery_app.send_task(
        task_name,
        kwargs={"job_id": job_id},
        queue=queue_name,
    )
    return str(result.id)


def dispatch_page_op_job(
    job_id: str,
    *,
    queue_name: str,
    task_name: str = TASK_BY_JOB_TYPE[JOB_TYPE_PAGE_OP],
) -> str:
    """Backward-compatible page-op dispatcher."""
    return dispatch_job(job_id, queue_name=queue_name, task_name=task_name)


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
        dispatcher: JobDispatcher = dispatch_job,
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
        return self._enqueue_mutation(
            document_id,
            job_type=JOB_TYPE_PAGE_OP,
            operations=operations,
            expected_base_version_id=expected_base_version_id,
            idempotency_key=idempotency_key,
            request_id=request_id,
        )

    def enqueue_text_edits(
        self,
        document_id: str,
        *,
        operations: Any,
        mode: str = "overlay",
        expected_base_version_id: str | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
    ) -> JobRecord:
        """Validate a text plan, persist a queued job, and dispatch it."""
        return self._enqueue_mutation(
            document_id,
            job_type=JOB_TYPE_TEXT_EDIT,
            operations=operations,
            mode=mode,
            expected_base_version_id=expected_base_version_id,
            idempotency_key=idempotency_key,
            request_id=request_id,
        )

    def _enqueue_mutation(
        self,
        document_id: str,
        *,
        job_type: str,
        operations: Any,
        expected_base_version_id: str | None,
        idempotency_key: str | None,
        request_id: str | None,
        mode: str = "page_op",
    ) -> JobRecord:
        """Shared enqueue flow for every immutable PDF mutation."""
        clean_id = self._require_uuid(document_id, code="INVALID_DOCUMENT_ID")

        if idempotency_key:
            existing = self._jobs.find_by_idempotency_key(idempotency_key)
            if existing is not None:
                if existing.document_id != clean_id or existing.job_type != job_type:
                    raise AppError(
                        code="IDEMPOTENCY_KEY_REUSE",
                        message="This idempotency key belongs to another job or document.",
                        status_code=status.HTTP_409_CONFLICT,
                    )
                return existing

        active = self._jobs.find_active_for_document(clean_id)
        if active is not None and not self._release_stale_job(active):
            raise AppError(
                code="ACTIVE_JOB_EXISTS",
                message=(
                    f"Job {active.job_id} is still {active.status} for this document. "
                    "Wait for it, or cancel it below; stuck jobs are released automatically "
                    f"after {self._settings.job_stale_timeout_seconds} seconds."
                ),
                status_code=status.HTTP_409_CONFLICT,
                active_job_id=active.job_id,
            )

        baseline = self._load_baseline(clean_id, expected_base_version_id)
        validated_operations = self._validate_operations(
            job_type,
            operations,
            baseline.source_bytes,
            mode=mode,
        )

        job = JobRecord.create(
            document_id=clean_id,
            job_type=job_type,
            queue_name=self._settings.celery_queue_pdf_ops,
            params_json={
                "operations": validated_operations,
                "mode": mode,
                "expected_base_version_id": expected_base_version_id,
            },
            idempotency_key=idempotency_key,
            request_id=request_id,
            created_at=utc_now_iso(),
            max_attempts=self._settings.celery_task_max_retries,
        )
        self._jobs.save(job)

        try:
            task_id = self._dispatcher(
                job.job_id,
                queue_name=job.queue_name,
                task_name=TASK_BY_JOB_TYPE[job_type],
            )
        except Exception as exc:  # noqa: BLE001 - broker failures must be honest
            logger.error("Failed to dispatch %s job %s: %s", job_type, job.job_id, type(exc).__name__)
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

    def _release_stale_job(self, job: JobRecord) -> bool:
        """Release a stuck queued/running job so a document can be edited again.

        A live worker refreshes `heartbeat_at` during processing. If a running
        job goes quiet beyond the configured timeout (or a cancel request is not
        honoured within the grace period), it is terminal and no longer blocks
        new work. The original PDF remains untouched either way.
        """
        now = datetime.now(timezone.utc)
        timeout = self._settings.job_stale_timeout_seconds

        if job.status == "queued":
            reference = _parse_timestamp(job.created_at)
            if reference is None or (now - reference).total_seconds() < timeout:
                return False
            released = replace(
                job,
                status="failed",
                error_code="STALE_JOB_RECOVERED",
                error_message="The queued job did not start in time and was released safely.",
                finished_at=utc_now_iso(),
            )
        elif job.status == "running":
            cancel_at = _parse_timestamp(job.cancel_requested_at)
            grace = min(timeout, self._settings.job_cancel_grace_seconds)
            if cancel_at is not None and (now - cancel_at).total_seconds() >= grace:
                released = replace(job, status="cancelled", finished_at=utc_now_iso())
            else:
                reference = (
                    _parse_timestamp(job.heartbeat_at)
                    or _parse_timestamp(job.started_at)
                    or _parse_timestamp(job.created_at)
                )
                if reference is None or (now - reference).total_seconds() < timeout:
                    return False
                released = replace(
                    job,
                    status="failed",
                    error_code="STALE_JOB_RECOVERED",
                    error_message="The worker stopped responding and the job was released safely.",
                    finished_at=utc_now_iso(),
                )
        else:
            return False

        self._jobs.save(released)
        logger.warning(
            "Released stale %s job %s for document %s", job.status, job.job_id, job.document_id
        )
        return True

    def _load_baseline(
        self,
        document_id: str,
        expected_base_version_id: str | None,
    ) -> _Baseline:
        """Resolve and validate the immutable source version used as an edit base."""
        try:
            document = self._documents.get_by_id(document_id)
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

        latest = self._get_latest_version(document_id)
        baseline_id = latest.version_id if latest else document_id
        if expected_base_version_id and str(expected_base_version_id) != baseline_id:
            raise AppError(
                code="VERSION_CONFLICT",
                message="The document changed since this edit was prepared. Reload and retry.",
                status_code=status.HTTP_409_CONFLICT,
            )

        source_bytes = self._read_pdf_bytes(
            self._version_storage if latest else self._source_storage,
            latest.storage_key if latest else document.storage_key,
            latest.file_size if latest else document.file_size,
        )
        return _Baseline(
            document=document,
            latest=latest,
            source_bytes=source_bytes,
            version_id=baseline_id,
        )

    @staticmethod
    def _validation_error(exc: PdfEngineError) -> AppError:
        return AppError(
            code=exc.code,
            message=exc.message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    def _validate_operations(
        self,
        job_type: str,
        operations: Any,
        source_bytes: bytes,
        *,
        mode: str,
    ) -> list[dict[str, Any]]:
        """Validate a submitted plan against the real source PDF before enqueue."""
        try:
            page_count = read_page_count(source_bytes)
            if job_type == JOB_TYPE_PAGE_OP:
                items: list[dict[str, Any]] = [
                    dict(item)
                    for item in validate_page_operations(
                        operations,
                        page_count,
                        self._settings.max_job_pages,
                    )
                ]
            elif job_type == JOB_TYPE_TEXT_EDIT:
                if mode == "inplace":
                    validator = validate_inplace_operations
                elif mode == "overlay":
                    validator = validate_text_operations
                else:
                    raise AppError(
                        code="INVALID_TEXT_EDIT_MODE",
                        message=f"Unsupported text edit mode '{mode}'.",
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    )
                items = [dict(item) for item in validator(operations, page_count=page_count)]
            else:
                raise AppError(
                    code="UNSUPPORTED_JOB_TYPE",
                    message="This PDF edit type is not supported.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
        except PdfEngineError as exc:
            raise self._validation_error(exc) from exc
        return items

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
            reference = _parse_timestamp(job.heartbeat_at) or _parse_timestamp(job.started_at)
            quiet_seconds = (
                (datetime.now(timezone.utc) - reference).total_seconds()
                if reference is not None
                else self._settings.job_cancel_grace_seconds
            )
            if quiet_seconds >= min(
                self._settings.job_stale_timeout_seconds,
                self._settings.job_cancel_grace_seconds,
            ):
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
        """Execute a queued page-operation job and commit a new version."""
        return self._process_mutation(
            job_id,
            job_type=JOB_TYPE_PAGE_OP,
            worker_id=worker_id,
            heartbeat=heartbeat,
        )

    def process_text_edits(
        self,
        job_id: str,
        *,
        worker_id: str | None = None,
        heartbeat: Callable[[JobRecord], None] | None = None,
    ) -> dict[str, Any]:
        """Execute a queued overlay text-edit job and commit a new version."""
        return self._process_mutation(
            job_id,
            job_type=JOB_TYPE_TEXT_EDIT,
            worker_id=worker_id,
            heartbeat=heartbeat,
        )

    def _process_mutation(
        self,
        job_id: str,
        *,
        job_type: str,
        worker_id: str | None,
        heartbeat: Callable[[JobRecord], None] | None,
    ) -> dict[str, Any]:
        """Shared worker flow for every immutable PDF mutation."""
        clean_id = self._require_uuid(job_id, code="INVALID_JOB_ID")
        job = self._jobs.get_by_id(clean_id)
        if job is None:
            logger.error("Worker received unknown job_id=%s", clean_id)
            return {"status": "skipped", "reason": "JOB_NOT_FOUND"}

        if job.job_type != job_type:
            logger.error("Worker task %s received job type %s", job_type, job.job_type)
            return {"status": "skipped", "reason": "JOB_TYPE_MISMATCH"}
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
            baseline = self._load_baseline(
                claimed.document_id,
                claimed.params_json.get("expected_base_version_id"),
            )
            self._beat(claimed, heartbeat)

            self._ensure_not_cancelled(claimed.job_id)
            result = self._apply_mutation(
                job_type,
                baseline.source_bytes,
                claimed.params_json.get("operations"),
                mode=claimed.params_json.get("mode", "page_op"),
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

            version_number = baseline.latest.version_number + 1 if baseline.latest else 1
            version = DocumentVersionRecord.create(
                document_id=claimed.document_id,
                version_id=version_id,
                version_number=version_number,
                parent_version_id=baseline.latest.version_id if baseline.latest else None,
                storage_key=stored.storage_key,
                file_size=stored.file_size,
                sha256_checksum=stored.sha256_checksum,
                page_count=result.page_count,
                creation_reason=job_type,
                created_at=utc_now_iso(),
            )
            self._versions.save(version)
            output_key = None  # ownership transferred to the committed version record

            payload: dict[str, Any] = {
                "document_id": claimed.document_id,
                "job_id": claimed.job_id,
                "version_id": version.version_id,
                "version_number": version.version_number,
                "parent_version_id": version.parent_version_id,
                "page_count": version.page_count,
                "applied_operations": result.applied_operations,
                **result.result_extras,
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
                "%s job %s committed version %s for document %s",
                job_type,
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
        ):
            return self._mark_failed(
                claimed,
                "STORAGE_ERROR",
                "A stored PDF could not be read or written safely.",
            )
        except OSError as exc:
            logger.exception("Storage failure in %s job %s: %s", job_type, claimed.job_id, exc)
            return self._mark_failed(
                claimed,
                "STORAGE_ERROR",
                "A storage error prevented the PDF edit from being saved.",
            )
        except Exception as exc:  # noqa: BLE001 - never leak stack traces to job status
            logger.exception("Unexpected failure in %s job %s: %s", job_type, claimed.job_id, exc)
            return self._mark_failed(
                claimed,
                JOB_FAILURE_CODE_BY_TYPE[job_type],
                "The PDF edit could not be completed.",
            )
        finally:
            if output_key:
                try:
                    self._version_storage.delete_file(output_key)
                except Exception:  # noqa: BLE001 - best-effort orphan cleanup
                    logger.warning("Could not clean orphaned version object %s", output_key)

    def _apply_mutation(
        self,
        job_type: str,
        source_bytes: bytes,
        operations: Any,
        *,
        mode: str,
    ) -> _AppliedMutation:
        """Run the matching engine adapter and normalize its safe result."""
        if job_type == JOB_TYPE_PAGE_OP:
            result = apply_page_operations(
                source_bytes,
                operations,
                max_pages=self._settings.max_job_pages,
            )
            return _AppliedMutation(
                output_bytes=result.output_bytes,
                page_count=result.page_count,
                applied_operations=result.applied_operations,
                result_extras={
                    "is_likely_scanned": result.is_likely_scanned,
                    "scanned_page_count": result.scanned_page_count,
                },
            )

        if job_type == JOB_TYPE_TEXT_EDIT:
            if mode == "inplace":
                result = apply_inplace_operations(
                    source_bytes,
                    operations,
                    max_pages=self._settings.max_job_pages,
                )
            elif mode == "overlay":
                result = apply_text_operations(
                    source_bytes,
                    operations,
                    max_pages=self._settings.max_job_pages,
                )
            else:
                raise AppError(
                    code="INVALID_TEXT_EDIT_MODE",
                    message=f"Unsupported text edit mode '{mode}'.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            inspection = inspect_pdf(result.output_bytes)
            return _AppliedMutation(
                output_bytes=result.output_bytes,
                page_count=result.page_count,
                applied_operations=result.applied_operations,
                result_extras={
                    "is_likely_scanned": inspection.is_likely_scanned,
                    "scanned_page_count": inspection.scanned_page_count,
                    "covered_regions": result.covered_regions,
                    "replaced_occurrences": result.replaced_occurrences,
                    "mode": mode,
                },
            )

        raise AppError(
            code="UNSUPPORTED_JOB_TYPE",
            message="This PDF edit type is not supported.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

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
        dispatcher=dispatcher or dispatch_job,
    )
