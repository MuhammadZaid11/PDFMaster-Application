"""Tests for API-031 page operations, Celery job state, and immutable versions."""

import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

from app.api.deps import get_job_service
from app.core.config import Settings
from app.main import create_app
from app.services.job_service import JobService, create_job_service
from app.workers.celery_app import celery_app


def _make_pdf(widths: list[int]) -> bytes:
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width=width, height=200)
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


def _upload(client: TestClient, pdf_bytes: bytes, filename: str = "pages.pdf") -> str:
    response = client.post(
        "/api/v1/documents/upload",
        files={"file": (filename, pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()["document_id"]


def _client_with_service(
    settings: Settings,
    service: JobService,
) -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_job_service] = lambda: service
    return TestClient(app)


def test_page_ops_creates_version_without_mutating_source(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_pdf([200, 300, 400])
    holder: dict[str, JobService] = {}

    def eager_dispatch(job_id: str, *, queue_name: str, task_name: str) -> str:
        holder["service"].process_page_ops(job_id)
        return "eager-task-1"

    service = create_job_service(settings, dispatcher=eager_dispatch)
    holder["service"] = service
    client = _client_with_service(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={
            "operations": [
                {"source_page": 3, "rotation": 90},
                {"source_page": 1, "rotation": 0},
            ]
        },
    )

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["queue_name"] == "pdf_ops"
    job_id = body["job_id"]

    job_response = client.get(f"/api/v1/jobs/{job_id}")
    assert job_response.status_code == 200
    job = job_response.json()
    assert job["status"] == "succeeded"
    assert job["progress_pct"] == 100
    assert job["result"]["version_number"] == 1
    assert job["result"]["page_count"] == 2

    # Original upload stays byte-for-byte intact; the new version is separate.
    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf
    assert len(list(settings.resolved_version_storage_dir.glob("*.pdf"))) == 1

    content = client.get(f"/api/v1/documents/{document_id}/content")
    assert content.status_code == 200
    reader = PdfReader(io.BytesIO(content.content))
    assert len(reader.pages) == 2
    assert int(reader.pages[0].mediabox.width) == 400
    assert int(reader.pages[1].mediabox.width) == 200
    assert reader.pages[0].rotation == 90
    assert reader.pages[1].rotation == 0


def test_invalid_page_plan_is_rejected_before_enqueue(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = create_job_service(settings, dispatcher=lambda *_args, **_kwargs: "never-used")
    client = _client_with_service(settings, service)
    document_id = _upload(client, _make_pdf([200, 200]))

    response = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={"operations": [{"source_page": 9, "rotation": 0}]},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PAGE_OPERATIONS"
    assert not settings.resolved_job_storage_dir.exists()


def test_idempotency_key_replays_existing_job(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    holder: dict[str, JobService] = {}

    def eager_dispatch(job_id: str, *, queue_name: str, task_name: str) -> str:
        holder["service"].process_page_ops(job_id)
        return "eager-task-2"

    service = create_job_service(settings, dispatcher=eager_dispatch)
    holder["service"] = service
    client = _client_with_service(settings, service)
    document_id = _upload(client, _make_pdf([200, 200]))
    headers = {"Idempotency-Key": "page-op-demo-001"}
    payload = {"operations": [{"source_page": 1, "rotation": 0}]}

    first = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json=payload,
        headers=headers,
    )
    second = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json=payload,
        headers=headers,
    )

    assert first.status_code == 202
    assert second.status_code == 202
    assert second.json()["job_id"] == first.json()["job_id"]
    assert len(list(settings.resolved_job_storage_dir.glob("*.json"))) == 1


def test_active_job_lock_and_queued_cancellation(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    # Dispatcher leaves the job queued so the active-job guard can be observed.
    service = create_job_service(settings, dispatcher=lambda *_args, **_kwargs: "queued-task")
    client = _client_with_service(settings, service)
    document_id = _upload(client, _make_pdf([200, 200]))
    payload = {"operations": [{"source_page": 2, "rotation": 0}]}

    first = client.post(f"/api/v1/documents/{document_id}/page-ops", json=payload)
    second = client.post(f"/api/v1/documents/{document_id}/page-ops", json=payload)

    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "ACTIVE_JOB_EXISTS"

    job_id = first.json()["job_id"]
    cancel = client.post(f"/api/v1/jobs/{job_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"

    third = client.post(f"/api/v1/documents/{document_id}/page-ops", json=payload)
    assert third.status_code == 202
    assert third.json()["job_id"] != job_id


def test_second_page_op_commits_version_two(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    holder: dict[str, JobService] = {}

    def eager_dispatch(job_id: str, *, queue_name: str, task_name: str) -> str:
        holder["service"].process_page_ops(job_id)
        return f"eager-{job_id}"

    service = create_job_service(settings, dispatcher=eager_dispatch)
    holder["service"] = service
    client = _client_with_service(settings, service)
    document_id = _upload(client, _make_pdf([200, 300]))

    first = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={"operations": [{"source_page": 1, "rotation": 0}]},
    )
    assert first.status_code == 202
    first_job = client.get(f"/api/v1/jobs/{first.json()['job_id']}").json()
    first_version_id = first_job["result"]["version_id"]

    second = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={
            "operations": [{"source_page": 1, "rotation": 90}],
            "expected_base_version_id": first_version_id,
        },
    )

    assert second.status_code == 202, second.text
    result = client.get(f"/api/v1/jobs/{second.json()['job_id']}").json()["result"]
    assert result["version_number"] == 2
    assert result["parent_version_id"] == first_version_id
    assert len(list(settings.resolved_version_storage_dir.glob("*.pdf"))) == 2


def test_broker_failure_is_reported_honestly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    service = create_job_service(settings)

    def fail_dispatch(*_args: Any, **_kwargs: Any) -> None:
        raise ConnectionError("redis broker details must never reach the client")

    monkeypatch.setattr(celery_app, "send_task", fail_dispatch)
    client = _client_with_service(settings, service)
    document_id = _upload(client, _make_pdf([200, 200]))

    response = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={"operations": [{"source_page": 1, "rotation": 0}]},
    )

    assert response.status_code == 503
    body = response.json()["error"]
    assert body["code"] == "JOB_DISPATCH_FAILED"
    assert "redis broker details" not in body["message"]

    records = list(settings.resolved_job_storage_dir.glob("*.json"))
    assert len(records) == 1
    stored = json.loads(records[0].read_text(encoding="utf-8"))
    assert stored["status"] == "failed"
    assert stored["error_code"] == "JOB_DISPATCH_FAILED"


def test_duplicate_page_is_committed_as_a_new_version(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    holder: dict[str, JobService] = {}

    def eager_dispatch(job_id: str, *, queue_name: str, task_name: str) -> str:
        holder["service"].process_page_ops(job_id)
        return f"eager-{job_id}"

    service = create_job_service(settings, dispatcher=eager_dispatch)
    holder["service"] = service
    client = _client_with_service(settings, service)
    document_id = _upload(client, _make_pdf([200, 300]))

    response = client.post(
        f"/api/v1/documents/{document_id}/page-ops",
        json={
            "operations": [
                {"source_page": 1, "rotation": 0},
                {"source_page": 1, "rotation": 90},
                {"source_page": 2, "rotation": 0},
            ]
        },
    )

    assert response.status_code == 202, response.text
    content = client.get(f"/api/v1/documents/{document_id}/content")
    reader = PdfReader(io.BytesIO(content.content))
    assert len(reader.pages) == 3
    assert int(reader.pages[0].mediabox.width) == 200
    assert int(reader.pages[1].mediabox.width) == 200
    assert reader.pages[1].rotation == 90
