"""Tests for true in-place text rewriting and immutable versions."""

import io
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ContentStream, NameObject
from reportlab.pdfgen import canvas

from app.api.deps import get_job_service
from app.core.config import Settings
from app.repositories.jobs import JobRecord
from app.main import create_app
from app.services.job_service import JobService, create_job_service


def _make_text_pdf(items: list[tuple[str, float, float]]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(300, 200))
    pdf.setFont("Helvetica", 14)
    for text, x, y in items:
        pdf.drawString(x, y, text)
    pdf.save()
    return buffer.getvalue()


def _make_raw_content_pdf(content: str) -> bytes:
    """Create a one-page PDF with explicit text operators for edge-case tests."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(300, 200))
    pdf.setFont("Helvetica", 14)
    pdf._code.append(content)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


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
        files={"file": ("inplace.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()["document_id"]


def _eager_service(settings: Settings) -> JobService:
    holder: dict[str, JobService] = {}

    def dispatch(job_id: str, *, queue_name: str, task_name: str) -> str:
        if task_name == "pdfmaster.process_text_edits":
            holder["service"].process_text_edits(job_id)
        return f"eager-{job_id}"

    service = create_job_service(settings, dispatcher=dispatch)
    holder["service"] = service
    return service


def _client(settings: Settings, service: JobService) -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_job_service] = lambda: service
    return TestClient(app)


def test_inplace_rewrite_styles_text_and_commits_version(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_text_pdf([("Hello PDF", 20, 150)])
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {
                    "page": 1,
                    "find": "Hello PDF",
                    "text": "Professional Edit",
                    "font_family": "Times",
                    "bold": True,
                    "italic": True,
                    "font_size": 18,
                    "color": "#B91C1C",
                    "align": "center",
                }
            ],
        },
    )
    assert response.status_code == 202, response.text
    body = response.json()
    job = client.get(f"/api/v1/jobs/{body['job_id']}").json()
    assert job["status"] == "succeeded", job
    assert job["result"]["mode"] == "inplace"
    assert job["result"]["replaced_occurrences"] == 1

    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf
    assert len(list(settings.resolved_version_storage_dir.glob("*.pdf"))) == 1

    served = client.get(f"/api/v1/documents/{document_id}/content").content
    extracted = PdfReader(io.BytesIO(served)).pages[0].extract_text() or ""
    assert "Professional Edit" in extracted
    assert "Hello PDF" not in extracted

    reader = PdfReader(io.BytesIO(served))
    page = reader.pages[0]
    fonts = page["/Resources"]["/Font"].get_object()
    added = [name for name in fonts if str(name).startswith("/PDFMasterFont")]
    assert len(added) == 1
    assert fonts[added[0]].get_object()["/BaseFont"] == "/Times-BoldItalic"

    content = ContentStream(page.get_contents(), reader)
    ops = [(list(operands), operator) for operands, operator in content.operations]
    assert any(
        operator == b"Tf" and operands[0] == added[0] for operands, operator in ops
    )
    assert any(
        operator == b"rg"
        and len(operands) == 3
        and all(abs(float(item) - expected) < 0.01 for item, expected in zip(operands, (0.725, 0.11, 0.11)))
        for operands, operator in ops
    )


def test_inplace_missing_text_fails_job_without_version(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_text_pdf([("Visible", 20, 150)])
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Missing", "text": "Replacement"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "TEXT_NOT_FOUND"
    assert not settings.resolved_version_storage_dir.exists()
    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf


def test_inplace_occurrence_and_replace_all(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_text_pdf([("Repeat", 20, 150), ("Repeat", 20, 120)])
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    single = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Repeat", "text": "Once", "occurrence": 2}
            ],
        },
    )
    assert single.status_code == 202, single.text
    first_job = client.get(f"/api/v1/jobs/{single.json()['job_id']}").json()
    assert first_job["status"] == "succeeded", first_job
    first_text = (PdfReader(io.BytesIO(client.get(f"/api/v1/documents/{document_id}/content").content)).pages[0].extract_text() or "")
    assert first_text.count("Once") == 1
    assert first_text.count("Repeat") == 1

    all_edits = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Repeat", "text": "All", "replace_all": True}
            ],
        },
    )
    assert all_edits.status_code == 202, all_edits.text
    second_job = client.get(f"/api/v1/jobs/{all_edits.json()['job_id']}").json()
    assert second_job["status"] == "succeeded", second_job
    assert second_job["result"]["replaced_occurrences"] == 1
    final_text = (PdfReader(io.BytesIO(client.get(f"/api/v1/documents/{document_id}/content").content)).pages[0].extract_text() or "")
    assert final_text.count("All") == 1
    assert "Repeat" not in final_text


def test_inplace_blank_page_fails_honestly_without_version(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(300, 200))
    pdf.showPage()
    pdf.save()
    source_pdf = buffer.getvalue()

    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Nothing", "text": "Something"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "failed"
    assert job["error_code"] in {"TEXT_NOT_FOUND", "UNSUPPORTED_CONTENT_STREAM"}
    assert not settings.resolved_version_storage_dir.exists()


def test_inplace_unsupported_characters_fail_job(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_text_pdf([("Hello PDF", 20, 150)])
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Hello PDF", "text": "مرحبا"}
            ],
        },
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"]["code"] == "UNSUPPORTED_TEXT_CHARACTER"
    assert not settings.resolved_version_storage_dir.exists()
    assert (settings.upload_storage_dir / f"{document_id}.pdf").read_bytes() == source_pdf


def test_inplace_edits_later_chunk_without_corrupting_preceding_text(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_raw_content_pdf(
        "BT /F1 14 Tf 1 0 0 1 20 150 Tm (Hello ) Tj (World) Tj ET"
    )
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "World", "text": "New", "color": "#1D4ED8"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "succeeded", job

    served = client.get(f"/api/v1/documents/{document_id}/content").content
    extracted = PdfReader(io.BytesIO(served)).pages[0].extract_text() or ""
    assert "Hello " in extracted
    assert "New" in extracted
    assert "World" not in extracted
    assert extracted.replace("\n", " ").strip() == "Hello New"


def test_inplace_rejects_embedded_subset_font(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_text_pdf([("Hello PDF", 20, 150)])

    reader = PdfReader(io.BytesIO(source_pdf))
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    fonts = writer.pages[0]["/Resources"]["/Font"].get_object()
    fonts["/F1"].get_object()[NameObject("/BaseFont")] = NameObject("/ABCDEF+Calibri")
    modified = io.BytesIO()
    writer.write(modified)
    writer.close()
    source_pdf = modified.getvalue()

    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Hello PDF", "text": "Replacement"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "failed", job
    assert job["error_code"] == "UNSUPPORTED_TEXT_FONT"
    assert not settings.resolved_version_storage_dir.exists()


def test_inplace_rejects_kerning_adjustments(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_raw_content_pdf(
        "BT /F1 14 Tf 1 0 0 1 20 150 Tm [(Hello) -120 ( PDF)] TJ ET"
    )
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Hello PDF", "text": "Replacement"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "failed", job
    assert job["error_code"] == "UNSUPPORTED_TEXT_STRUCTURE"
    assert not settings.resolved_version_storage_dir.exists()


def test_inplace_rejects_character_spacing(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_raw_content_pdf(
        "BT /F1 14 Tf 2 Tc 1 0 0 1 20 150 Tm (Hello PDF) Tj ET"
    )
    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, source_pdf)

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Hello PDF", "text": "Replacement"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "failed", job
    assert job["error_code"] == "UNSUPPORTED_TEXT_STRUCTURE"
    assert not settings.resolved_version_storage_dir.exists()


def test_inplace_type3_or_custom_font_page_reports_unsupported_font_instead_of_not_found(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    source_pdf = _make_text_pdf([("Hello PDF", 20, 150)])

    reader = PdfReader(io.BytesIO(source_pdf))
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    fonts = writer.pages[0]["/Resources"]["/Font"].get_object()
    font_obj = fonts["/F1"].get_object()
    font_obj[NameObject("/Subtype")] = NameObject("/Type0")
    font_obj[NameObject("/BaseFont")] = NameObject("/BAAAAA+Cinzel-Bold")
    modified = io.BytesIO()
    writer.write(modified)
    writer.close()

    service = _eager_service(settings)
    client = _client(settings, service)
    document_id = _upload(client, modified.getvalue())

    response = client.post(
        f"/api/v1/documents/{document_id}/text-edit",
        json={
            "mode": "inplace",
            "operations": [
                {"page": 1, "find": "Different decoded text", "text": "Replacement"}
            ],
        },
    )
    assert response.status_code == 202, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
    assert job["status"] == "failed", job
    assert job["error_code"] == "UNSUPPORTED_TEXT_FONT"
    assert "Overlay" in (job["error_message"] or "")
    assert not settings.resolved_version_storage_dir.exists()
