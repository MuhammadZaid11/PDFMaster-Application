"""Tests for POST /api/v1/documents/upload validation, security, and cleanup."""

from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.api.v1.documents import get_storage_backend
from app.core.config import Settings
from app.main import create_app
from app.services.storage import LocalStorageBackend

MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<<>>endobj\n"
    b"trailer<<>>\n"
    b"%%EOF\n"
)


def _make_upload_client(
    storage_dir: Path,
    *,
    max_upload_size_mb: int = 1,
    chunk_size_bytes: int = 1024,
) -> TestClient:
    settings = Settings(
        app_name="PDFMaster API",
        app_version="1.0.0",
        environment="test",
        upload_storage_dir=storage_dir,
        max_upload_size_mb=max_upload_size_mb,
        upload_chunk_size_bytes=chunk_size_bytes,
    )
    app = create_app(settings)
    return TestClient(app)


def test_valid_pdf_upload_stores_under_uuid_and_hides_paths(tmp_path: Path) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("quarterly-report.pdf", MINIMAL_PDF, "application/pdf")},
    )

    assert response.status_code == 201
    body = response.json()
    doc_id = body["document_id"]
    UUID(doc_id)  # Raises ValueError if not a valid UUID.

    assert body["original_filename"] == "quarterly-report.pdf"
    assert body["file_size"] == len(MINIMAL_PDF)
    assert body["content_type"] == "application/pdf"
    assert body["upload_status"] == "uploaded"
    assert "created_at" in body

    # Ensure no internal filesystem path or storage key is leaked.
    raw = response.text
    assert str(tmp_path) not in raw
    assert "uploads" not in raw
    assert "storage_key" not in body

    saved_files = list(storage_dir.iterdir())
    assert saved_files == [storage_dir / f"{doc_id}.pdf"]
    assert saved_files[0].read_bytes() == MINIMAL_PDF


@pytest.mark.parametrize("bad_name", ["notes.txt", "malware.exe", "page.html", "noextension"])
def test_invalid_extension_is_rejected(tmp_path: Path, bad_name: str) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": (bad_name, MINIMAL_PDF, "application/pdf")},
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"
    assert not storage_dir.exists() or list(storage_dir.iterdir()) == []


@pytest.mark.parametrize("bad_mime", ["text/html", "application/octet-stream", "image/png"])
def test_invalid_mime_type_is_rejected(tmp_path: Path, bad_mime: str) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("fake.pdf", MINIMAL_PDF, bad_mime)},
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert not storage_dir.exists() or list(storage_dir.iterdir()) == []


@pytest.mark.parametrize("bad_content", [b"<html><script>alert(1)</script></html>", b"%PDF"])
def test_invalid_pdf_signature_is_rejected_and_cleaned_up(
    tmp_path: Path,
    bad_content: bytes,
) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("spoofed.pdf", bad_content, "application/pdf")},
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "INVALID_PDF_SIGNATURE"
    assert list(storage_dir.iterdir()) == []


def test_empty_file_is_rejected_and_cleaned_up(tmp_path: Path) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "EMPTY_FILE"
    assert list(storage_dir.iterdir()) == []


def test_oversized_upload_is_rejected_and_partial_file_cleaned_up(tmp_path: Path) -> None:
    storage_dir = tmp_path / "uploads"
    # Max size is 1 MB; send 1 MB + 128 bytes.
    client = _make_upload_client(storage_dir, max_upload_size_mb=1, chunk_size_bytes=64 * 1024)
    oversized_pdf = MINIMAL_PDF + b"0" * (1024 * 1024 + 128)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("too-big.pdf", oversized_pdf, "application/pdf")},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"
    assert list(storage_dir.iterdir()) == []


def test_duplicate_filenames_generate_distinct_documents(tmp_path: Path) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    first = client.post(
        "/api/v1/documents/upload",
        files={"file": ("invoice.pdf", MINIMAL_PDF, "application/pdf")},
    )
    second = client.post(
        "/api/v1/documents/upload",
        files={"file": ("invoice.pdf", MINIMAL_PDF + b"\n% second copy\n", "application/pdf")},
    )

    assert first.status_code == 201
    assert second.status_code == 201
    id_1 = first.json()["document_id"]
    id_2 = second.json()["document_id"]
    assert id_1 != id_2
    assert len(list(storage_dir.iterdir())) == 2


@pytest.mark.parametrize(
    ("raw_name", "expected_display"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Windows\\System32\\secret.pdf", "secret.pdf"),
    ],
)
def test_path_traversal_filename_is_sanitized_and_contained(
    tmp_path: Path,
    raw_name: str,
    expected_display: str,
) -> None:
    storage_dir = tmp_path / "uploads"
    client = _make_upload_client(storage_dir)

    response = client.post(
        "/api/v1/documents/upload",
        files={"file": (raw_name, MINIMAL_PDF, "application/pdf")},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["original_filename"] == expected_display
    saved_path = storage_dir / f"{body['document_id']}.pdf"
    assert saved_path.exists()
    assert saved_path.resolve().is_relative_to(storage_dir.resolve())


def test_storage_failure_returns_safe_500_and_cleans_up_partial_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage_dir = tmp_path / "uploads"
    settings = Settings(
        app_name="PDFMaster API",
        app_version="1.0.0",
        environment="test",
        upload_storage_dir=storage_dir,
        max_upload_size_mb=1,
        upload_chunk_size_bytes=1024,
    )
    app = create_app(settings)
    app.dependency_overrides[get_storage_backend] = lambda: LocalStorageBackend(storage_dir)

    real_open = open
    call_count = 0

    class FailingWriter:
        def __init__(self, wrapped):
            self._wrapped = wrapped

        def write(self, data: bytes) -> int:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return self._wrapped.write(data)
            raise OSError(f"Simulated disk full at {storage_dir}")

        def flush(self) -> None:
            self._wrapped.flush()

        def fileno(self) -> int:
            return self._wrapped.fileno()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            self._wrapped.close()
            return False

    import os as _os

    real_fdopen = _os.fdopen

    def failing_fdopen(fd: int, mode: str = "r", *args, **kwargs):
        return FailingWriter(real_fdopen(fd, mode, *args, **kwargs))

    assert real_open is not None
    monkeypatch.setattr(_os, "fdopen", failing_fdopen)

    client = TestClient(app)
    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("report.pdf", MINIMAL_PDF + b"x" * 2048, "application/pdf")},
    )

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "STORAGE_ERROR"
    assert str(storage_dir) not in response.text
    assert list(storage_dir.iterdir()) == []
