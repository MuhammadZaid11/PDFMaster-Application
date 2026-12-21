"""Local JSON job-state repository (pre-PostgreSQL R1 dev adapter).

Job records are persisted outside public static directories and behind a
repository interface so PostgreSQL can replace this adapter without changing
the API or Celery worker contracts (ENT-09, MOD-07).
"""

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

logger = logging.getLogger(__name__)

ACTIVE_JOB_STATUSES = frozenset({"queued", "running"})
MUTATING_JOB_TYPES = frozenset(
    {"page_op", "ocr", "compress", "redact", "sign", "text_replace"}
)


class CorruptedJobError(Exception):
    """Raised when a stored job record cannot be parsed or trusted."""


@dataclass(frozen=True)
class JobRecord:
    """Trusted server-side state for one asynchronous PDF job."""

    job_id: str
    document_id: str
    job_type: str
    queue_name: str
    status: str
    progress_pct: int
    attempts: int
    max_attempts: int
    params_json: dict[str, Any]
    result_json: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    idempotency_key: str | None
    celery_task_id: str | None
    worker_id: str | None
    request_id: str | None
    created_by: str
    heartbeat_at: str | None
    cancel_requested_at: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None

    @classmethod
    def create(
        cls,
        *,
        document_id: str,
        job_type: str,
        queue_name: str,
        params_json: dict[str, Any],
        idempotency_key: str | None = None,
        request_id: str | None = None,
        created_by: str = "local-dev",
        max_attempts: int = 3,
        job_id: str | None = None,
        created_at: str,
    ) -> "JobRecord":
        """Build a normalized queued job record with a canonical UUID."""
        return cls(
            job_id=str(UUID(job_id)) if job_id else str(uuid4()),
            document_id=str(UUID(document_id)),
            job_type=job_type,
            queue_name=queue_name,
            status="queued",
            progress_pct=0,
            attempts=0,
            max_attempts=max_attempts,
            params_json=params_json,
            result_json=None,
            error_code=None,
            error_message=None,
            idempotency_key=idempotency_key.strip() if idempotency_key else None,
            celery_task_id=None,
            worker_id=None,
            request_id=request_id,
            created_by=created_by,
            heartbeat_at=None,
            cancel_requested_at=None,
            created_at=created_at,
            started_at=None,
            finished_at=None,
        )


class JobRepository(Protocol):
    """Abstract job-state store used by API services and Celery workers."""

    def save(self, record: JobRecord) -> None:
        """Persist a job record atomically."""
        ...

    def get_by_id(self, job_id: str) -> JobRecord | None:
        """Return a job by canonical UUID, or None when absent."""
        ...

    def list_all(self) -> list[JobRecord]:
        """Return all stored job records."""
        ...

    def find_by_idempotency_key(self, key: str) -> JobRecord | None:
        """Return the job created for an idempotency key, if any."""
        ...

    def find_active_for_document(
        self,
        document_id: str,
        *,
        job_type: str | None = None,
    ) -> JobRecord | None:
        """Return an active mutating job for a document, optionally filtered by type."""
        ...


class JsonFileJobRepository:
    """Stores one JSON file per job outside the upload and static directories."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()

    def _resolve_safe_path(self, filename: str) -> Path:
        candidate = (self._base_dir / filename).resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise ValueError("Resolved job path escapes the configured job directory.")
        return candidate

    @staticmethod
    def _validate_job_id(job_id: str) -> str:
        return str(UUID(job_id))

    @staticmethod
    def _remove_silently(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def save(self, record: JobRecord) -> None:
        safe_id = self._validate_job_id(record.job_id)
        self._base_dir.mkdir(parents=True, exist_ok=True)

        final_path = self._resolve_safe_path(f"{safe_id}.json")
        temp_path = self._resolve_safe_path(f"{safe_id}.{uuid4().hex}.json.part")
        payload = json.dumps(asdict(record), ensure_ascii=False).encode("utf-8")

        try:
            fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            temp_path.replace(final_path)
        except Exception:
            self._remove_silently(temp_path)
            raise

    def _parse_record(self, payload: Any, expected_id: str) -> JobRecord:
        if not isinstance(payload, dict):
            raise CorruptedJobError("Stored job metadata has an invalid structure.")

        try:
            job_id = str(UUID(str(payload["job_id"])))
            if job_id != expected_id:
                raise CorruptedJobError("Stored job metadata identity mismatch.")
            return JobRecord(
                job_id=job_id,
                document_id=str(UUID(str(payload["document_id"]))),
                job_type=str(payload["job_type"]),
                queue_name=str(payload["queue_name"]),
                status=str(payload["status"]),
                progress_pct=int(payload.get("progress_pct", 0)),
                attempts=int(payload.get("attempts", 0)),
                max_attempts=int(payload.get("max_attempts", 3)),
                params_json=payload.get("params_json") or {},
                result_json=payload.get("result_json"),
                error_code=payload.get("error_code"),
                error_message=payload.get("error_message"),
                idempotency_key=payload.get("idempotency_key"),
                celery_task_id=payload.get("celery_task_id"),
                worker_id=payload.get("worker_id"),
                request_id=payload.get("request_id"),
                created_by=str(payload.get("created_by", "local-dev")),
                heartbeat_at=payload.get("heartbeat_at"),
                cancel_requested_at=payload.get("cancel_requested_at"),
                created_at=str(payload["created_at"]),
                started_at=payload.get("started_at"),
                finished_at=payload.get("finished_at"),
            )
        except CorruptedJobError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise CorruptedJobError("Stored job metadata is incomplete or invalid.") from exc

    def get_by_id(self, job_id: str) -> JobRecord | None:
        safe_id = self._validate_job_id(job_id)
        path = self._resolve_safe_path(f"{safe_id}.json")
        if not path.exists():
            return None
        if not path.is_file():
            raise CorruptedJobError("Job metadata entry is not a regular file.")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CorruptedJobError("Failed to read stored job metadata.") from exc
        return self._parse_record(raw, safe_id)

    def list_all(self) -> list[JobRecord]:
        if not self._base_dir.exists():
            return []

        records: list[JobRecord] = []
        for path in sorted(self._base_dir.glob("*.json")):
            if not path.is_file():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                records.append(self._parse_record(raw, path.stem))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, CorruptedJobError):
                logger.warning("Skipping unreadable job metadata file: %s", path.name)
                continue
        return records

    def find_by_idempotency_key(self, key: str) -> JobRecord | None:
        wanted = key.strip()
        if not wanted:
            return None
        for record in self.list_all():
            if record.idempotency_key == wanted:
                return record
        return None

    def find_active_for_document(
        self,
        document_id: str,
        *,
        job_type: str | None = None,
    ) -> JobRecord | None:
        wanted_id = str(UUID(document_id))
        if job_type is not None and job_type not in MUTATING_JOB_TYPES:
            raise ValueError(f"Unsupported mutating job type: {job_type}")
        wanted_types = {job_type} if job_type is not None else MUTATING_JOB_TYPES
        for record in self.list_all():
            if (
                record.document_id == wanted_id
                and record.job_type in wanted_types
                and record.status in ACTIVE_JOB_STATUSES
            ):
                return record
        return None
