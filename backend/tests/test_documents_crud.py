"""Tests for document CRUD, trash/restore, and immutable-byte guarantees."""

import io
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.api.deps import get_job_service
from app.core.config import Settings
from app.main import create_app
from app.services.job_service import create_job_service


def _make_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    output = io.BytesIO()
    writer.write(output)
    writer.close()
    return output.getvalue()


def _settings(tmp_path: Path) -> Settings:
    root = tmp_path / "storage"
    return Settings(
        app_name="PDFMaster API",
        app_version="1.0.0",
        environment="test",
        upload_storage_dir=root / "uploads",
        upload_metadata_dir=root / "metadata",
        version_storage_dir=root / "versions",
        version_metadata_dir=root / "version-metadata",
        job_storage_dir=root / "jobs",
        max_upload_size_mb=1,
        upload_chunk_size_bytes=1024,
    )


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


def _upload(client: TestClient, pdf_bytes: bytes) -> str:
    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()["document_id"]


def test_list_and_get_document_return_safe_metadata(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = _client(settings)
    document_id = _upload(client, _make_pdf())

    listing = client.get("/api/v1/documents")
    assert listing.status_code == 200, listing.text
    items = listing.json()
    assert len(items) == 1
    item = items[0]
    assert item["document_id"] == document_id
    assert item["title"] == "report.pdf"
    assert item["page_count"] is None
    assert item["version_number"] == 1
    assert item["is_starred"] is False
    assert item["is_trashed"] is False
    assert "storage_key" not in item
    assert "sha256_checksum" not in item

    detail = client.get(f"/api/v1/documents/{document_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json() == item

    invalid = client.get("/api/v1/documents/not-a-uuid")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


def test_update_metadata_does_not_touch_pdf_bytes(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = _client(settings)
    source_pdf = _make_pdf()
    document_id = _upload(client, source_pdf)

    response = client.patch(
        f"/api/v1/documents/{document_id}",
        json={
            "title": "  Q3 Report  ",
            "description": "  Reviewed by the team  ",
            "is_starred": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Q3 Report"
    assert body["description"] == "Reviewed by the team"
    assert body["is_starred"] is True

    cleared = client.patch(
        f"/api/v1/documents/{document_id}",
        json={"description": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["description"] is None
    assert cleared.json()["title"] == "Q3 Report"

    unsafe = client.patch(
        f"/api/v1/documents/{document_id}",
        json={"title": "../outside.pdf"},
    )
    assert unsafe.status_code == 400
    assert unsafe.json()["error"]["code"] == "INVALID_FILENAME"

    too_long = client.patch(
        f"/api/v1/documents/{document_id}",
        json={"description": "x" * 1001},
    )
    assert too_long.status_code == 422
    assert too_long.json()["error"]["code"] == "DESCRIPTION_TOO_LONG"

    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf
    assert client.get(f"/api/v1/documents/{document_id}").json()["title"] == "Q3 Report"


def test_delete_hides_document_and_restore_brings_it_back(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = _client(settings)
    source_pdf = _make_pdf()
    document_id = _upload(client, source_pdf)

    deleted = client.delete(f"/api/v1/documents/{document_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["is_trashed"] is True
    assert deleted.json()["deleted_at"] is not None

    assert client.get("/api/v1/documents").json() == []
    detail = client.get(f"/api/v1/documents/{document_id}")
    assert detail.status_code == 404
    assert detail.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
    content = client.get(f"/api/v1/documents/{document_id}/content")
    assert content.status_code == 404
    assert content.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    trash = client.get("/api/v1/documents?include_deleted=true")
    assert trash.status_code == 200, trash.text
    assert len(trash.json()) == 1
    assert trash.json()[0]["is_trashed"] is True

    restored = client.post(f"/api/v1/documents/{document_id}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["is_trashed"] is False
    assert restored.json()["deleted_at"] is None
    assert client.get(f"/api/v1/documents/{document_id}").status_code == 200
    assert len(client.get("/api/v1/documents").json()) == 1
    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf


def test_deleted_document_rejects_page_operations(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = create_job_service(settings, dispatcher=lambda *_args, **_kwargs: "unused")
    app = create_app(settings)
    app.dependency_overrides[get_job_service] = lambda: service
    client = TestClient(app)
    document_id = _upload(client, _make_pdf())

    assert client.delete(f"/api/v1/documents/{document_id}").status_code == 200

    response = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={"operations": [{"source_page": 1, "rotation": 0}]},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
    assert not settings.resolved_job_storage_dir.exists()
