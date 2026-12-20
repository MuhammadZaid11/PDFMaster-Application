"""Immutable document-version metadata repository (local JSON R1 dev adapter).

Versions are write-once records. The source upload is never overwritten; a
successful background job creates a new UUID binary plus a new version record.
"""

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

logger = logging.getLogger(__name__)


class CorruptedVersionError(Exception):
    """Raised when stored version metadata cannot be parsed or trusted."""


@dataclass(frozen=True)
class DocumentVersionRecord:
    """Trusted metadata for one immutable PDF snapshot (ENT-05)."""

    version_id: str
    document_id: str
    version_number: int
    parent_version_id: str | None
    storage_key: str
    file_size: int
    sha256_checksum: str
    page_count: int
    creation_reason: str
    created_at: str

    @classmethod
    def create(
        cls,
        *,
        document_id: str,
        version_number: int,
        storage_key: str,
        file_size: int,
        sha256_checksum: str,
        page_count: int,
        creation_reason: str,
        created_at: str,
        parent_version_id: str | None = None,
        version_id: str | None = None,
    ) -> "DocumentVersionRecord":
        """Build a normalized version record with a canonical UUID."""
        return cls(
            version_id=str(UUID(version_id)) if version_id else str(uuid4()),
            document_id=str(UUID(document_id)),
            version_number=version_number,
            parent_version_id=str(UUID(parent_version_id)) if parent_version_id else None,
            storage_key=storage_key,
            file_size=file_size,
            sha256_checksum=sha256_checksum,
            page_count=page_count,
            creation_reason=creation_reason,
            created_at=created_at,
        )


class DocumentVersionRepository(Protocol):
    """Abstract store for immutable document versions."""

    def save(self, record: DocumentVersionRecord) -> None:
        """Persist a version record atomically."""
        ...

    def list_by_document(self, document_id: str) -> list[DocumentVersionRecord]:
        """Return versions for a document, newest first."""
        ...

    def get_latest(self, document_id: str) -> DocumentVersionRecord | None:
        """Return the highest committed version for a document, if any."""
        ...


class JsonFileDocumentVersionRepository:
    """Stores one JSON metadata file per immutable version."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()

    def _resolve_safe_path(self, filename: str) -> Path:
        candidate = (self._base_dir / filename).resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise ValueError("Resolved version path escapes the configured metadata directory.")
        return candidate

    @staticmethod
    def _validate_version_id(version_id: str) -> str:
        return str(UUID(version_id))

    @staticmethod
    def _remove_silently(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def save(self, record: DocumentVersionRecord) -> None:
        safe_id = self._validate_version_id(record.version_id)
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

    def _parse_record(self, payload: object, expected_id: str) -> DocumentVersionRecord:
        if not isinstance(payload, dict):
            raise CorruptedVersionError("Stored version metadata has an invalid structure.")

        try:
            version_id = str(UUID(str(payload["version_id"])))
            if version_id != expected_id:
                raise CorruptedVersionError("Stored version metadata identity mismatch.")
            return DocumentVersionRecord(
                version_id=version_id,
                document_id=str(UUID(str(payload["document_id"]))),
                version_number=int(payload["version_number"]),
                parent_version_id=(
                    str(UUID(str(payload["parent_version_id"])))
                    if payload.get("parent_version_id")
                    else None
                ),
                storage_key=str(payload["storage_key"]),
                file_size=int(payload["file_size"]),
                sha256_checksum=str(payload["sha256_checksum"]),
                page_count=int(payload["page_count"]),
                creation_reason=str(payload["creation_reason"]),
                created_at=str(payload["created_at"]),
            )
        except CorruptedVersionError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise CorruptedVersionError("Stored version metadata is incomplete or invalid.") from exc

    def list_by_document(self, document_id: str) -> list[DocumentVersionRecord]:
        wanted_id = str(UUID(document_id))
        if not self._base_dir.exists():
            return []

        records: list[DocumentVersionRecord] = []
        for path in sorted(self._base_dir.glob("*.json")):
            if not path.is_file():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                record = self._parse_record(raw, path.stem)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, CorruptedVersionError):
                logger.warning("Skipping unreadable version metadata file: %s", path.name)
                continue
            if record.document_id == wanted_id:
                records.append(record)

        return sorted(records, key=lambda item: item.version_number, reverse=True)

    def get_latest(self, document_id: str) -> DocumentVersionRecord | None:
        versions = self.list_by_document(document_id)
        return versions[0] if versions else None
