"""PDF engine adapter behind MOD-08 (ADR-007).

R1 scope: inspect page geometry, detect likely scanned pages, and apply an
ordered page plan (reorder / rotate / delete / duplicate) into a brand-new PDF
byte stream. Repeating a source page in the plan duplicates it. The source bytes
are never modified. OCR, compression, redaction, and signing remain R2+
extensions of this same interface.
"""

import io
import logging
from dataclasses import dataclass
from typing import Any

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)

ALLOWED_ROTATIONS = frozenset({0, 90, 180, 270})
MIN_TEXT_CHARS_FOR_NATIVE_PAGE = 24


class PdfEngineError(Exception):
    """Safe, user-facing PDF engine failure with a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class TransientPdfEngineError(PdfEngineError):
    """Retryable engine failure (e.g. temporary read/stream disruption)."""


@dataclass(frozen=True)
class PdfInspection:
    """Lightweight, non-content-leaking PDF inspection result."""

    page_count: int
    scanned_page_count: int
    is_likely_scanned: bool


@dataclass(frozen=True)
class PageOperationResult:
    """New PDF bytes plus safe metadata derived from the source document."""

    output_bytes: bytes
    page_count: int
    scanned_page_count: int
    is_likely_scanned: bool
    applied_operations: int


def _open_reader(pdf_bytes: bytes) -> PdfReader:
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        if reader.is_encrypted:
            # Empty-password encryption is common for "permissions-only" PDFs.
            # Anything password-protected is rejected without leaking details.
            if reader.decrypt("") == 0:
                raise PdfEngineError(
                    code="ENCRYPTED_PDF",
                    message="Password-protected PDFs cannot be processed yet.",
                )
        page_count = len(reader.pages)
    except PdfEngineError:
        raise
    except (PdfReadError, ValueError, TypeError, OSError) as exc:
        logger.warning("PDF engine rejected an unreadable document: %s", type(exc).__name__)
        raise PdfEngineError(
            code="INVALID_PDF",
            message="The PDF could not be read safely. It may be corrupted.",
        ) from exc

    if page_count == 0:
        raise PdfEngineError(
            code="EMPTY_PDF",
            message="The PDF has no pages to process.",
        )
    return reader


def _has_image_xobject(page: Any) -> bool:
    """Check for raster/image XObjects without extracting or logging page content."""
    try:
        resources = page.get("/Resources")
        if resources is None:
            return False
        resources = resources.get_object()
        xobjects = resources.get("/XObject")
        if xobjects is None:
            return False
        xobjects = xobjects.get_object()
        for value in xobjects.values():
            obj = value.get_object()
            if obj.get("/Subtype") == "/Image":
                return True
    except Exception:  # noqa: BLE001 - inspection must never break a page op
        return False
    return False


def inspect_pdf(pdf_bytes: bytes) -> PdfInspection:
    """Flag likely image-only pages for the viewer's OCR guidance banner."""
    reader = _open_reader(pdf_bytes)
    scanned = 0

    for page in reader.pages:
        try:
            text_length = len((page.extract_text() or "").strip())
        except Exception:  # noqa: BLE001 - extract_text can fail on odd fonts
            text_length = 0
        if text_length < MIN_TEXT_CHARS_FOR_NATIVE_PAGE and _has_image_xobject(page):
            scanned += 1

    page_count = len(reader.pages)
    return PdfInspection(
        page_count=page_count,
        scanned_page_count=scanned,
        is_likely_scanned=scanned > 0 and scanned >= max(1, (page_count + 1) // 2),
    )


def read_page_count(pdf_bytes: bytes) -> int:
    """Return the source page count without inspecting page text."""
    return len(_open_reader(pdf_bytes).pages)


def validate_page_operations(
    operations: Any,
    source_page_count: int,
    max_pages: int,
) -> list[dict[str, int]]:
    if not isinstance(operations, list) or not operations:
        raise PdfEngineError(
            code="INVALID_PAGE_OPERATIONS",
            message="At least one page operation is required.",
        )
    if len(operations) > max_pages:
        raise PdfEngineError(
            code="TOO_MANY_PAGES",
            message=f"A page plan may contain at most {max_pages} pages.",
        )

    validated: list[dict[str, int]] = []
    for index, item in enumerate(operations):
        if not isinstance(item, dict):
            raise PdfEngineError(
                code="INVALID_PAGE_OPERATIONS",
                message=f"Page operation #{index + 1} has an invalid shape.",
            )
        source_page = item.get("source_page")
        rotation = item.get("rotation")
        if (
            not isinstance(source_page, int)
            or isinstance(source_page, bool)
            or source_page < 1
            or source_page > source_page_count
        ):
            raise PdfEngineError(
                code="INVALID_PAGE_OPERATIONS",
                message=f"Page operation #{index + 1} references an unknown source page.",
            )
        if (
            not isinstance(rotation, int)
            or isinstance(rotation, bool)
            or rotation not in ALLOWED_ROTATIONS
        ):
            raise PdfEngineError(
                code="INVALID_PAGE_OPERATIONS",
                message=f"Page operation #{index + 1} has an unsupported rotation.",
            )
        validated.append({"source_page": source_page, "rotation": rotation})
    return validated


def apply_page_operations(
    pdf_bytes: bytes,
    operations: Any,
    *,
    max_pages: int = 1000,
) -> PageOperationResult:
    """Build a new PDF from the supplied ordered page plan.

    Omitted source pages are deleted; repeated source pages are duplicated. The
    source PDF bytes are read-only.
    """
    reader = _open_reader(pdf_bytes)
    source_page_count = len(reader.pages)
    validated = validate_page_operations(operations, source_page_count, max_pages)

    writer = PdfWriter()
    try:
        for item in validated:
            source_page = reader.pages[item["source_page"] - 1]
            added = writer.add_page(source_page)
            if item["rotation"]:
                added.rotate(item["rotation"])

        try:
            metadata = reader.metadata
            if metadata:
                writer.add_metadata(dict(metadata))
        except Exception:  # noqa: BLE001 - broken metadata must not fail page ops
            logger.info("Skipped unreadable PDF metadata during page operation.")

        output = io.BytesIO()
        writer.write(output)
        output_bytes = output.getvalue()
    except PdfEngineError:
        raise
    except (PdfReadError, ValueError, TypeError, OSError) as exc:
        logger.warning("PDF engine failed to rebuild document: %s", type(exc).__name__)
        raise PdfEngineError(
            code="PAGE_OP_FAILED",
            message="The page changes could not be applied to this PDF.",
        ) from exc
    finally:
        writer.close()

    inspection = inspect_pdf(output_bytes)
    return PageOperationResult(
        output_bytes=output_bytes,
        page_count=inspection.page_count,
        scanned_page_count=inspection.scanned_page_count,
        is_likely_scanned=inspection.is_likely_scanned,
        applied_operations=len(validated),
    )
