"""Tests for overlay text editing, async jobs, and immutable versions."""

import io
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

from app.api.deps import get_job_service
from app.core.config import Settings
from app.main import create_app
from app.services.job_service import JobService, create_job_service


def _make_pdf(page_count: int = 1) -> bytes:
    writer = PdfWriter()
    for index in range(page_count):
        writer.add_blank_page(width=300 + index * 10, height=200)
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


def _upload(client: TestClient, pdf_bytes: bytes) -> str:
    response = client.post(
        "/api/v1/documents/upload",
        files={"file": ("text.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()["document_id"]


def _eager_service(settings: Settings) -> tuple[JobService, JobService]:
    holder: dict[str, JobService] = {}

    def dispatch(job_id: str, *, queue_name: str, task_name: str) -> str:
        if task_name == "pdfmaster.process_text_edits":
            holder["service"].process_text_edits(job_id)
        elif task_name == "pdfmaster.process_page_ops":
            holder["service"].process_page_ops(job_id)
        return f"eager-{job_id}"

    service = create_job_service(settings, dispatcher=dispatch)
    holder["service"] = service
    return service, service


def _client(settings: Settings, service: JobService) -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_job_service] = lambda: service
    return TestClient(app)


def test_text_edit_commits_new_version_without_mutating_source(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_pdf()
    service, _ = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "operations": [
                {
                    "page": 1,
                    "x": 20,
                    "y": 40,
                    "text": "Hello PDF",
                    "font_size": 14,
                    "color": "#111827",
                    "max_width": 200,
                    "cover": True,
                }
            ]
        },
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["queue_name"] == "pdf_ops"

    job = client.get(f"/api/v1/jobs/{body['job_id']}").json()
    assert job["job_type"] == "text_replace"
    assert job["status"] == "succeeded"
    assert job["result"]["version_number"] == 1
    assert job["result"]["applied_operations"] == 1
    assert job["result"]["covered_regions"] == 1

    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf
    assert len(list(settings.resolved_version_storage_dir.glob("*.pdf"))) == 1

    content = client.get(f"/api/v1/documents/{document_id}/content")
    assert content.status_code == 200
    reader = PdfReader(io.BytesIO(content.content))
    assert "Hello PDF" in (reader.pages[0].extract_text() or "")


def test_text_edit_after_page_op_commits_version_two(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service, _ = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, _make_pdf(2))

    first = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={"operations": [{"source_page": 2, "rotation": 0}]},
    )
    assert first.status_code == 202, first.text
    first_job = client.get(f"/api/v1/jobs/{first.json()['job_id']}").json()
    first_version_id = first_job["result"]["version_id"]

    second = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "operations": [
                {
                    "page": 1,
                    "x": 18,
                    "y": 30,
                    "text": "Second edit",
                    "max_width": 200,
                }
            ],
            "expected_base_version_id": first_version_id,
        },
    )
    assert second.status_code == 202, second.text
    result = client.get(f"/api/v1/jobs/{second.json()['job_id']}").json()["result"]
    assert result["version_number"] == 2
    assert result["parent_version_id"] == first_version_id
    assert result["page_count"] == 1
    assert len(list(settings.resolved_version_storage_dir.glob("*.pdf"))) == 2


def test_invalid_text_plan_is_rejected_before_enqueue(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = create_job_service(settings, dispatcher=lambda *_args, **_kwargs: "never-used")
    client = _client(settings, service)
    document_id = _upload(client, _make_pdf())

    invalid_page = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={"operations": [{"page": 9, "x": 10, "y": 10, "text": "Nope"}]},
    )
    assert invalid_page.status_code == 422
    assert invalid_page.json()["error"]["code"] == "INVALID_TEXT_PAGE"

    empty_text = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={"operations": [{"page": 1, "x": 10, "y": 10, "text": "   "}]},
    )
    assert empty_text.status_code == 422
    assert empty_text.json()["error"]["code"] == "EMPTY_TEXT_EDIT"

    unicode_text = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={"operations": [{"page": 1, "x": 10, "y": 10, "text": "你好"}]},
    )
    assert unicode_text.status_code == 422
    assert unicode_text.json()["error"]["code"] == "UNSUPPORTED_TEXT_CHARACTER"

    assert not settings.resolved_job_storage_dir.exists()


def test_page_op_and_text_edit_share_active_job_lock(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = create_job_service(settings, dispatcher=lambda *_args, **_kwargs: "queued-task")
    client = _client(settings, service)
    document_id = _upload(client, _make_pdf())

    first = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={"operations": [{"source_page": 1, "rotation": 0}]},
    )
    second = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={"operations": [{"page": 1, "x": 10, "y": 10, "text": "Blocked"}]},
    )

    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "ACTIVE_JOB_EXISTS"


def test_text_edit_supports_custom_cover_color_and_rejects_invalid_color(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service, _ = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, _make_pdf())

    invalid = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "overlay",
            "operations": [
                {
                    "page": 1,
                    "x": 20,
                    "y": 40,
                    "text": "Bad cover",
                    "cover": True,
                    "cover_color": "cream",
                }
            ],
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_COVER_COLOR"

    valid = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "overlay",
            "operations": [
                {
                    "page": 1,
                    "x": 20,
                    "y": 40,
                    "text": "Cream background",
                    "cover": True,
                    "cover_color": "#FAF8F2",
                }
            ],
        },
    )
    assert valid.status_code == 202, valid.text
    job = client.get(f"/api/v1/jobs/{valid.json()['job_id']}").json()
    assert job["status"] == "succeeded"
    assert job["result"]["covered_regions"] == 1
    assert job["result"]["mode"] == "overlay"


def test_unknown_text_edit_mode_is_rejected(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service, _ = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, _make_pdf())

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "invalid_mode",
            "operations": [{"page": 1, "x": 10, "y": 10, "text": "Nope"}],
        },
    )
    assert response.status_code == 422
