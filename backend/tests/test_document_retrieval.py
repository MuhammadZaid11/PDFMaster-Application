"""Tests for GET /api/v1/documents/{document_id}/content retrieval and security."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

SAMPLE_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<< /Type /Catalog >>endobj\n"
    b"trailer<< /Root 1 0 R >>\n"
    b"%%EOF\n"
)


def _make_client(tmp_path: Path) -> tuple[TestClient, Path, Path]:
    storage_dir = tmp_path / "storage" / "uploads"
    metadata_dir = tmp_path / "storage" / "metadata"
    settings = Settings(
        app_name="PDFMaster API",
        app_version="1.0.0",
        environment="test",
        upload_storage_dir=storage_dir,
        upload_metadata_dir=metadata_dir,
        max_upload_size_mb=1,
        upload_chunk_size_bytes=1024,
    )
    app = create_app(settings)
    return TestClient(app), storage_dir, metadata_dir


def _upload_sample(client: TestClient, filename: str = "contract.pdf", content: bytes = SAMPLE_PDF) -> str:
    res = client.post(
        "/api/v1/documents/upload",
        files={"file": (filename, content, "application/pdf")},
    )
    assert res.status_code == 201
    return res.json()["document_id"]


def test_valid_pdf_retrieval_streams_inline_with_safe_headers(tmp_path: Path) -> None:
    client, storage_dir, _ = _make_client(tmp_path)
    doc_id = _upload_sample(client, filename="annual-report.pdf")

    response = client.get(f"/api/v1/documents/{doc_id}/content")

    assert response.status_code == 200
    assert response.content == SAMPLE_PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'inline; filename="annual-report.pdf"'
    assert response.headers["content-length"] == str(len(SAMPLE_PDF))
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert str(storage_dir) not in str(response.headers)


def test_missing_document_returns_404_envelope(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    missing_id = str(uuid4())

    response = client.get(f"/api/v1/documents/{missing_id}/content")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "DOCUMENT_NOT_FOUND"
    assert body["error"]["request_id"]
    assert str(tmp_path) not in response.text


@pytest.mark.parametrize("bad_id", ["not-a-uuid", "12345", "..%2F..%2Fetc%2Fpasswd"])
def test_invalid_document_id_is_rejected(tmp_path: Path, bad_id: str) -> None:
    client, _, _ = _make_client(tmp_path)

    response = client.get(f"/api/v1/documents/{bad_id}/content")

    assert response.status_code in (404, 422)
    assert "error" in response.json()
    assert str(tmp_path) not in response.text


def test_missing_storage_file_returns_safe_404(tmp_path: Path) -> None:
    client, storage_dir, _ = _make_client(tmp_path)
    doc_id = _upload_sample(client)

    # Simulate an orphaned metadata record whose backing binary was removed.
    stored_file = storage_dir / f"{doc_id}.pdf"
    stored_file.unlink()

    response = client.get(f"/api/v1/documents/{doc_id}/content")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "DOCUMENT_FILE_MISSING"
    assert str(storage_dir) not in response.text


@pytest.mark.parametrize("corrupt_bytes", [b"", b"NOT A PDF", SAMPLE_PDF + b"extra"])
def test_corrupted_storage_file_returns_safe_500(tmp_path: Path, corrupt_bytes: bytes) -> None:
    client, storage_dir, _ = _make_client(tmp_path)
    doc_id = _upload_sample(client)

    stored_file = storage_dir / f"{doc_id}.pdf"
    stored_file.write_bytes(corrupt_bytes)

    response = client.get(f"/api/v1/documents/{doc_id}/content")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "CORRUPTED_DOCUMENT_FILE"
    assert str(storage_dir) not in response.text


def test_tampered_metadata_storage_key_cannot_read_arbitrary_file(tmp_path: Path) -> None:
    client, _, metadata_dir = _make_client(tmp_path)
    doc_id = _upload_sample(client)

    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP SECRET", encoding="utf-8")

    meta_path = metadata_dir / f"{doc_id}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["storage_key"] = str(secret_file)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    response = client.get(f"/api/v1/documents/{doc_id}/content")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "CORRUPTED_DOCUMENT_FILE"
    assert "TOP SECRET" not in response.text
    assert str(tmp_path) not in response.text


def test_header_injection_and_unicode_filename_are_sanitized(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)
    doc_id = _upload_sample(client, filename='café"report.pdf')

    response = client.get(f"/api/v1/documents/{doc_id}/content")

    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("inline; ")
    assert "\r" not in disposition and "\n" not in disposition
    assert "filename*=UTF-8''" in disposition
