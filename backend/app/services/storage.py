"""Storage adapter interface and local filesystem implementation (ADR-005, FR-006).

Keeping binary persistence behind StorageBackend allows migrating from local disk (R1)
to AWS S3 (R2) without rewriting upload validation or business services.
"""

import hashlib
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID, uuid4

PDF_MAGIC_PREFIX = b"%PDF-"


class EmptyUploadError(Exception):
    """Raised when an uploaded stream contains zero bytes."""


class InvalidPdfSignatureError(Exception):
    """Raised when the uploaded stream does not start with the %PDF- header."""


class FileTooLargeError(Exception):
    """Raised when an uploaded stream exceeds the configured maximum size."""


class StoredFileNotFoundError(Exception):
    """Raised when metadata references a PDF binary that is missing from storage."""


class CorruptedStoredFileError(Exception):
    """Raised when a stored PDF file fails integrity checks (empty, bad header, size mismatch)."""


@dataclass(frozen=True)
class StoredFileResult:
    """Internal result returned by storage adapters (never exposed directly to clients)."""

    storage_key: str
    file_size: int
    sha256_checksum: str


class OpenedPdfStream:
    """Chunked reader over an already-verified PDF handle with guaranteed close."""

    def __init__(self, handle: BinaryIO, file_size: int, chunk_size: int) -> None:
        self._handle = handle
        self.file_size = file_size
        self._chunk_size = chunk_size
        self._closed = False

    def iter_chunks(self) -> Iterator[bytes]:
        """Yield file bytes in bounded chunks and always close the underlying handle."""
        try:
            while True:
                chunk = self._handle.read(self._chunk_size)
                if not chunk:
                    break
                yield chunk
        finally:
            self.close()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._handle.close()


class StorageBackend(Protocol):
    """Abstract binary storage backend for PDF uploads and retrieval."""

    async def save_pdf_stream(
        self,
        document_id: str,
        chunks: AsyncIterator[bytes],
        *,
        max_size_bytes: int,
    ) -> StoredFileResult:
        """Validate, stream, and atomically store a PDF under a server-generated UUID key."""
        ...

    def open_pdf_stream(
        self,
        storage_key: str,
        *,
        expected_size: int | None = None,
        chunk_size: int = 1024 * 1024,
    ) -> OpenedPdfStream:
        """Verify and open a stored PDF for streaming by trusted server-side storage_key."""
        ...

    def delete_file(self, storage_key: str) -> None:
        """Best-effort delete of a stored object key (used for rollback cleanup)."""
        ...


class LocalStorageBackend:
    """Local filesystem storage backend writing files strictly outside public static dirs."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()

    def _resolve_safe_path(self, filename: str) -> Path:
        """Resolve a filename inside base_dir and reject any path traversal attempt."""
        candidate = (self._base_dir / filename).resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise ValueError("Resolved storage path escapes the configured storage directory.")
        return candidate

    def _ensure_base_dir(self) -> None:
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _validate_document_id(document_id: str) -> str:
        """Ensure the storage key derives exclusively from a valid canonical UUID."""
        parsed = UUID(document_id)
        return str(parsed)

    @classmethod
    def _validate_storage_key(cls, storage_key: str) -> str:
        """Require storage keys to strictly match '<canonical-uuid>.pdf'."""
        if not storage_key.endswith(".pdf"):
            raise ValueError("Invalid storage key format.")
        stem = storage_key[:-4]
        safe_id = cls._validate_document_id(stem)
        canonical = f"{safe_id}.pdf"
        if storage_key != canonical:
            raise ValueError("Storage key must be canonical.")
        return canonical

    @staticmethod
    def _remove_silently(path: Path | None) -> None:
        if path is None:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    async def save_pdf_stream(
        self,
        document_id: str,
        chunks: AsyncIterator[bytes],
        *,
        max_size_bytes: int,
    ) -> StoredFileResult:
        """Stream a PDF into a unique .part file, verify header/size, then atomically commit.

        Any validation or I/O error removes the partial file before propagating.
        """
        safe_id = self._validate_document_id(document_id)
        storage_key = f"{safe_id}.pdf"
        self._ensure_base_dir()

        final_path = self._resolve_safe_path(storage_key)
        temp_path = self._resolve_safe_path(f"{safe_id}.pdf.part")

        hasher = hashlib.sha256()
        total_bytes = 0
        header_buf = bytearray()
        header_checked = False
        committed = False

        try:
            fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                async for chunk in chunks:
                    if not chunk:
                        continue

                    total_bytes += len(chunk)
                    if total_bytes > max_size_bytes:
                        raise FileTooLargeError("File exceeds maximum allowed size.")

                    if not header_checked:
                        needed = len(PDF_MAGIC_PREFIX) - len(header_buf)
                        header_buf.extend(chunk[:needed])
                        if len(header_buf) >= len(PDF_MAGIC_PREFIX):
                            if bytes(header_buf) != PDF_MAGIC_PREFIX:
                                raise InvalidPdfSignatureError(
                                    "File content does not match a valid PDF signature."
                                )
                            header_checked = True

                    handle.write(chunk)
                    hasher.update(chunk)

                if total_bytes == 0:
                    raise EmptyUploadError("Uploaded file is empty.")

                if not header_checked:
                    raise InvalidPdfSignatureError(
                        "File content does not match a valid PDF signature."
                    )

                handle.flush()
                os.fsync(handle.fileno())

            # Atomic rename on the same filesystem ensures callers never observe half-written PDFs.
            temp_path.replace(final_path)
            committed = True

            return StoredFileResult(
                storage_key=storage_key,
                file_size=total_bytes,
                sha256_checksum=hasher.hexdigest(),
            )
        except Exception:
            self._remove_silently(temp_path)
            if not committed:
                self._remove_silently(final_path)
            raise

    def open_pdf_stream(
        self,
        storage_key: str,
        *,
        expected_size: int | None = None,
        chunk_size: int = 1024 * 1024,
    ) -> OpenedPdfStream:
        """Open a verified PDF binary using a canonical server-generated storage key."""
        safe_key = self._validate_storage_key(storage_key)
        target_path = self._resolve_safe_path(safe_key)

        if not target_path.exists():
            raise StoredFileNotFoundError("Stored PDF file was not found.")
        if not target_path.is_file():
            raise CorruptedStoredFileError("Stored PDF entry is not a regular file.")

        handle = target_path.open("rb")
        try:
            file_size = os.fstat(handle.fileno()).st_size
            if file_size <= 0:
                raise CorruptedStoredFileError("Stored PDF file is empty.")
            if expected_size is not None and file_size != expected_size:
                raise CorruptedStoredFileError("Stored PDF file size does not match metadata.")

            header = handle.read(len(PDF_MAGIC_PREFIX))
            if header != PDF_MAGIC_PREFIX:
                raise CorruptedStoredFileError("Stored PDF file has an invalid signature.")

            handle.seek(0)
            return OpenedPdfStream(handle=handle, file_size=file_size, chunk_size=chunk_size)
        except Exception:
            handle.close()
            raise

    def save_pdf_bytes(
        self,
        object_id: str,
        payload: bytes,
        *,
        max_size_bytes: int | None = None,
    ) -> StoredFileResult:
        """Atomically store an in-memory PDF produced by a worker.

        This is intentionally synchronous so it can run inside Celery tasks.
        The same UUID-key containment and %PDF- validation rules as uploads apply.
        """
        safe_id = self._validate_document_id(object_id)
        storage_key = f"{safe_id}.pdf"
        self._ensure_base_dir()

        if not payload:
            raise EmptyUploadError("Generated PDF is empty.")
        if not payload.startswith(PDF_MAGIC_PREFIX):
            raise InvalidPdfSignatureError("Generated file is not a valid PDF.")
        if max_size_bytes is not None and len(payload) > max_size_bytes:
            raise FileTooLargeError("Generated PDF exceeds the configured size limit.")

        final_path = self._resolve_safe_path(storage_key)
        temp_path = self._resolve_safe_path(f"{safe_id}.{uuid4().hex}.pdf.part")

        try:
            fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            temp_path.replace(final_path)
            return StoredFileResult(
                storage_key=storage_key,
                file_size=len(payload),
                sha256_checksum=hashlib.sha256(payload).hexdigest(),
            )
        except Exception:
            self._remove_silently(temp_path)
            raise

    def delete_file(self, storage_key: str) -> None:
        """Delete a stored object key safely (no-op if already absent)."""
        safe_key = self._validate_storage_key(storage_key)
        self._remove_silently(self._resolve_safe_path(safe_key))
