"""Text-overlay PDF editing engine (R1 text edit MVP).

Arbitrary PDF content streams cannot be reliably rewritten in-place: fonts,
encodings, and spacing differ per document. This engine therefore performs a
safe, deterministic overlay edit: it optionally covers a region with white and
draws new Helvetica text on top, producing a brand-new PDF byte stream. The
source PDF is never modified.
"""

import io
import logging
import re
from dataclasses import dataclass
from typing import Any

from pypdf import PdfWriter
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from app.services.pdf_engine import PdfEngineError, _open_reader

logger = logging.getLogger(__name__)

MAX_TEXT_OPERATIONS = 100
MAX_TEXT_LENGTH = 500
MIN_FONT_SIZE = 4
MAX_FONT_SIZE = 96
MAX_COORDINATE = 10_000
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class TextEditError(PdfEngineError):
    """Safe, user-facing failure for text edit validation/application."""


@dataclass(frozen=True)
class TextEditResult:
    """New PDF bytes and safe metadata derived from the edit."""

    output_bytes: bytes
    page_count: int
    applied_operations: int
    covered_regions: int


def validate_text_operations(operations: Any, *, page_count: int) -> list[dict[str, Any]]:
    """Validate a browser-supplied text plan before any job is persisted."""
    if not isinstance(operations, list) or not operations:
        raise TextEditError("EMPTY_TEXT_PLAN", "Add at least one text edit.")

    if len(operations) > MAX_TEXT_OPERATIONS:
        raise TextEditError(
            "TOO_MANY_TEXT_EDITS",
            f"A document can have at most {MAX_TEXT_OPERATIONS} text edits per save.",
        )

    validated: list[dict[str, Any]] = []
    for index, raw in enumerate(operations, start=1):
        if not isinstance(raw, dict):
            raise TextEditError("INVALID_TEXT_EDIT", f"Text edit {index} has an invalid shape.")

        page = raw.get("page")
        if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= page_count:
            raise TextEditError("INVALID_TEXT_PAGE", f"Text edit {index} points to an invalid page.")

        text = raw.get("text")
        if not isinstance(text, str) or not text.strip():
            raise TextEditError("EMPTY_TEXT_EDIT", f"Text edit {index} has no text.")
        if len(text) > MAX_TEXT_LENGTH:
            raise TextEditError(
                "TEXT_TOO_LONG",
                f"Text edit {index} must be at most {MAX_TEXT_LENGTH} characters.",
            )
        try:
            text.encode("latin-1")
        except UnicodeEncodeError as exc:
            raise TextEditError(
                "UNSUPPORTED_TEXT_CHARACTER",
                "Only Latin letters, numbers, and common punctuation are supported by the built-in PDF font.",
            ) from exc

        x = _number(raw.get("x"), f"x coordinate of text edit {index}")
        y = _number(raw.get("y"), f"y coordinate of text edit {index}")
        if not 0 <= x <= MAX_COORDINATE or not 0 <= y <= MAX_COORDINATE:
            raise TextEditError("INVALID_TEXT_POSITION", f"Text edit {index} is outside the page.")

        font_size = raw.get("font_size", 12)
        if not isinstance(font_size, (int, float)) or isinstance(font_size, bool):
            raise TextEditError("INVALID_FONT_SIZE", f"Text edit {index} has an invalid font size.")
        font_size = float(font_size)
        if not MIN_FONT_SIZE <= font_size <= MAX_FONT_SIZE:
            raise TextEditError(
                "INVALID_FONT_SIZE",
                f"Font size must be between {MIN_FONT_SIZE} and {MAX_FONT_SIZE}.",
            )

        color = raw.get("color", "#111827")
        if not isinstance(color, str) or not _HEX_COLOR_RE.fullmatch(color):
            raise TextEditError("INVALID_TEXT_COLOR", f"Text edit {index} has an invalid color.")

        max_width = raw.get("max_width", 320)
        if not isinstance(max_width, (int, float)) or isinstance(max_width, bool):
            raise TextEditError("INVALID_TEXT_WIDTH", f"Text edit {index} has an invalid width.")
        max_width = float(max_width)
        if not 20 <= max_width <= 2000:
            raise TextEditError("INVALID_TEXT_WIDTH", "Text width must be between 20 and 2000.")

        validated.append(
            {
                "page": page,
                "x": float(x),
                "y": float(y),
                "text": text,
                "font_size": font_size,
                "color": color,
                "max_width": max_width,
                "cover": bool(raw.get("cover", True)),
            }
        )

    return validated


def apply_text_operations(
    source_bytes: bytes,
    operations: Any,
    *,
    max_pages: int,
) -> TextEditResult:
    """Apply validated overlay edits and return a fresh PDF byte stream."""
    reader = _open_reader(source_bytes)
    page_count = len(reader.pages)
    if page_count > max_pages:
        raise TextEditError("TOO_MANY_PAGES", "This document exceeds the page limit for editing.")

    validated = validate_text_operations(operations, page_count=page_count)
    covered = 0
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)

    for op in validated:
        page = writer.pages[op["page"] - 1]
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        if op["x"] + 2 > width or op["y"] + 2 > height:
            raise TextEditError("INVALID_TEXT_POSITION", "A text edit is outside the page bounds.")

        lines = _split_lines(op["text"], op["font_size"], op["max_width"])
        line_height = op["font_size"] * 1.25
        text_height = line_height * len(lines)
        if op["y"] + text_height > height:
            raise TextEditError(
                "INVALID_TEXT_POSITION",
                "A text edit extends beyond the top of the page.",
            )

        buffer = io.BytesIO()
        overlay = canvas.Canvas(buffer, pagesize=(width, height))
        if op["cover"]:
            cover_width = min(op["max_width"] + 6, width - op["x"] + 2)
            cover_height = min(text_height + 6, height - op["y"] + 2)
            overlay.setFillColorRGB(1, 1, 1)
            overlay.rect(op["x"] - 2, op["y"] - 2, cover_width, cover_height, fill=1, stroke=0)
            covered += 1

        overlay.setFillColor(HexColor(op["color"]))
        overlay.setFont("Helvetica", op["font_size"])
        baseline = op["y"] + (len(lines) - 1) * line_height
        for line in lines:
            overlay.drawString(op["x"], baseline, line)
            baseline -= line_height
        overlay.save()
        buffer.seek(0)

        overlay_reader = _open_reader(buffer.getvalue())
        page.merge_page(overlay_reader.pages[0])

    output = io.BytesIO()
    writer.write(output)
    writer.close()
    return TextEditResult(
        output_bytes=output.getvalue(),
        page_count=page_count,
        applied_operations=len(validated),
        covered_regions=covered,
    )


def _split_lines(text: str, font_size: float, max_width: float) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        if not paragraph.strip():
            lines.append("")
            continue
        lines.extend(simpleSplit(paragraph, "Helvetica", font_size, max_width))
    return lines or [""]


def _number(value: Any, label: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TextEditError("INVALID_TEXT_POSITION", f"The {label} must be a number.")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise TextEditError("INVALID_TEXT_POSITION", f"The {label} must be finite.")
    return number
