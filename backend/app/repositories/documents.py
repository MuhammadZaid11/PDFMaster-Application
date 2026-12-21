"""Server-side document metadata repository (local JSON adapter for pre-DB R1 dev).

Keeps document metadata lookup behind DocumentMetadataRepository so PostgreSQL (ENT-04/ENT-05)
can replace the local JSON file store cleanly without modifying API routes or retrieval logic.
"""

import json
import logging
import os
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DocumentRecord:
    """Trusted server-side document metadata (storage_key is never exposed to clients)."""

    document_id: str
    original_filename: str
    storage_key: str
    file_size: int
    sha256_checksum: str
    content_type: str
    upload_status: str
    created_at: str
    title: str | None = None
    description: str | None = None
    is_starred: bool = False
    updated_at: str | None = None
    deleted_at: str | None = None

    @classmethod
    def create(
        cls,
        *,
        document_id: str,
        original_filename: str,
        storage_key: str,
        file_size: int,
        sha256_checksum: str,
        content_type: str,
        upload_status: str,
        created_at: datetime,
        title: str | None = None,
        description: str | None = None,
        is_starred: bool = False,
        updated_at: datetime | None = None,
        deleted_at: datetime | None = None,
    ) -> "DocumentRecord":
        return cls(
            document_id=str(UUID(document_id)),
            original_filename=original_filename,
            storage_key=storage_key,
            file_size=file_size,
            sha256_checksum=sha256_checksum,
            content_type=content_type,
            upload_status=upload_status,
            created_at=created_at.isoformat(),
            title=title,
            description=description,
            is_starred=is_starred,
            updated_at=(updated_at or created_at).isoformat(),
            deleted_at=deleted_at.isoformat() if deleted_at else None,
        )


class CorruptedMetadataError(Exception):
    """Raised when stored document metadata cannot be parsed or validated."""


class DocumentMetadataRepository(Protocol):
    """Abstract repository for looking up trusted document metadata by UUID."""

    def save(self, record: DocumentRecord) -> None:
        """Persist a document metadata record atomically."""
        ...

    def get_by_id(self, document_id: str) -> DocumentRecord | None:
        """Return the document record for a canonical UUID, or None if not found."""
        ...

    def list_all(self) -> list[DocumentRecord]:
        """Return every stored document metadata record."""
        ...


class JsonFileDocumentRepository:
    """Stores one JSON metadata file per document outside public static directories."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()

    def _resolve_safe_path(self, filename: str) -> Path:
        candidate = (self._base_dir / filename).resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise ValueError("Resolved metadata path escapes the configured metadata directory.")
        return candidate

    @staticmethod
    def _validate_document_id(document_id: str) -> str:
        return str(UUID(document_id))

    @staticmethod
    def _remove_silently(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def save(self, record: DocumentRecord) -> None:
        safe_id = self._validate_document_id(record.document_id)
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

    def get_by_id(self, document_id: str) -> DocumentRecord | None:
        safe_id = self._validate_document_id(document_id)
        path = self._resolve_safe_path(f"{safe_id}.json")

        if not path.exists():
            return None
        if not path.is_file():
            raise CorruptedMetadataError("Metadata entry is not a regular file.")

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CorruptedMetadataError("Failed to read stored document metadata.") from exc

        return self._parse_record(raw, safe_id)

    def list_all(self) -> list[DocumentRecord]:
        """Return all readable records, skipping individually corrupted files."""
        if not self._base_dir.exists():
            return []

        records: list[DocumentRecord] = []
        for path in sorted(self._base_dir.glob("*.json")):
            if not path.is_file():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                record = self._parse_record(raw, path.stem)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, CorruptedMetadataError):
                logger.warning("Skipping unreadable document metadata file: %s", path.name)
                continue
            records.append(record)
        return records

    def _parse_record(self, raw: object, expected_id: str) -> DocumentRecord:
        """Validate and convert raw JSON into a DocumentRecord."""
        if not isinstance(raw, dict):
            raise CorruptedMetadataError("Stored document metadata has an invalid structure.")
        try:
            record_id = str(UUID(str(raw["document_id"])))
            storage_key = str(raw["storage_key"])
            if record_id != expected_id or storage_key != f"{record_id}.pdf":
                raise CorruptedMetadataError("Stored document metadata identity mismatch.")
            file_size = int(raw["file_size"])
            if file_size <= 0:
                raise CorruptedMetadataError("Stored document metadata has an invalid file size.")
            return DocumentRecord(
                document_id=record_id,
                original_filename=str(raw["original_filename"]),
                storage_key=storage_key,
                file_size=file_size,
                sha256_checksum=str(raw["sha256_checksum"]),
                content_type=str(raw["content_type"]),
                upload_status=str(raw["upload_status"]),
                created_at=str(raw["created_at"]),
                title=(str(raw["title"]) if raw.get("title") is not None else None),
                description=(
                    str(raw["description"]) if raw.get("description") is not None else None
                ),
                is_starred=bool(raw.get("is_starred", False)),
                updated_at=(str(raw["updated_at"]) if raw.get("updated_at") else None),
                deleted_at=(str(raw["deleted_at"]) if raw.get("deleted_at") else None),
            )
        except CorruptedMetadataError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise CorruptedMetadataError("Stored document metadata is incomplete or invalid.") from exc
