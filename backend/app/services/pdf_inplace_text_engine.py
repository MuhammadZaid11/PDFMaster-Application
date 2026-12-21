"""In-place text rewriting for PDFs with readable text operators.

This is a real content-stream edit, not an overlay. It is intentionally narrow:
text must be showable with built-in PDF fonts and must appear as one text-showing
operator. Unsupported PDFs fail with a safe error instead of pretending success.
Every successful edit returns a brand-new PDF; the source bytes are untouched.
"""

import io
import logging
from dataclasses import dataclass, replace
from typing import Any

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    ContentStream,
    DictionaryObject,
    FloatObject,
    NameObject,
    TextStringObject,
)

from app.services.pdf_engine import _open_reader
from app.services.pdf_fonts import (
    FONT_FAMILIES,
    TEXT_ALIGNMENTS,
    is_editable_builtin_font,
    is_subset_font,
    measure_text,
    normalize_base_font,
    resolve_base_font,
)
from app.services.pdf_text_engine import (
    MAX_FONT_SIZE,
    MAX_TEXT_LENGTH,
    MIN_FONT_SIZE,
    TextEditError,
    TextEditResult,
    _HEX_COLOR_RE,
)

logger = logging.getLogger(__name__)

Matrix = tuple[float, float, float, float, float, float]
Color = tuple[float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
TEXT_SHOW_OPERATORS = frozenset({b"Tj", b"TJ", b"'", b'"'})
MAX_OCCURRENCE = 100


@dataclass
class _TextState:
    font_name: NameObject | None = None
    font_size: float = 12.0
    color: Color = (0.0, 0.0, 0.0)
    tm: Matrix = IDENTITY
    tlm: Matrix = IDENTITY
    leading: float = 0.0
    char_spacing: float = 0.0
    word_spacing: float = 0.0
    horiz_scaling: float = 100.0
    rise: float = 0.0
    matrix_reliable: bool = True


@dataclass
class _PendingEdit:
    spec: dict[str, Any]
    seen: int = 0
    done: bool = False


def validate_inplace_operations(operations: Any, *, page_count: int) -> list[dict[str, Any]]:
    """Validate a true in-place text plan before a job is persisted."""
    if not isinstance(operations, list) or not operations:
        raise TextEditError("EMPTY_TEXT_PLAN", "Add at least one text edit.")

    validated: list[dict[str, Any]] = []
    seen_targets: set[tuple[int, str]] = set()
    for index, raw in enumerate(operations, start=1):
        if not isinstance(raw, dict):
            raise TextEditError("INVALID_TEXT_EDIT", f"Text edit {index} has an invalid shape.")

        page = raw.get("page")
        if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= page_count:
            raise TextEditError("INVALID_TEXT_PAGE", f"Text edit {index} points to an invalid page.")

        find_text = raw.get("find")
        if not isinstance(find_text, str) or not find_text.strip():
            raise TextEditError("FIND_TEXT_REQUIRED", f"Text edit {index} has no source text.")
        if "\n" in find_text or "\r" in find_text:
            raise TextEditError(
                "MULTILINE_FIND_UNSUPPORTED",
                "Select one visible text line at a time for in-place replacement.",
            )
        if len(find_text) > MAX_TEXT_LENGTH:
            raise TextEditError(
                "TEXT_TOO_LONG",
                f"Source text for edit {index} must be at most {MAX_TEXT_LENGTH} characters.",
            )

        text = raw.get("text")
        if not isinstance(text, str) or not text.strip():
            raise TextEditError("EMPTY_TEXT_EDIT", f"Text edit {index} has no replacement text.")
        if "\n" in text or "\r" in text:
            raise TextEditError(
                "MULTILINE_TEXT_UNSUPPORTED",
                "In-place replacement text must be a single line.",
            )
        if len(text) > MAX_TEXT_LENGTH:
            raise TextEditError(
                "TEXT_TOO_LONG",
                f"Text edit {index} must be at most {MAX_TEXT_LENGTH} characters.",
            )

        try:
            find_text.encode("latin-1")
            text.encode("latin-1")
        except UnicodeEncodeError as exc:
            raise TextEditError(
                "UNSUPPORTED_TEXT_CHARACTER",
                "Only Latin letters, numbers, and common punctuation are supported by built-in PDF fonts.",
            ) from exc

        occurrence = raw.get("occurrence", 1)
        if (
            not isinstance(occurrence, int)
            or isinstance(occurrence, bool)
            or not 1 <= occurrence <= MAX_OCCURRENCE
        ):
            raise TextEditError(
                "INVALID_OCCURRENCE",
                f"Occurrence for text edit {index} must be between 1 and {MAX_OCCURRENCE}.",
            )

        replace_all = raw.get("replace_all", False)
        if not isinstance(replace_all, bool):
            raise TextEditError("INVALID_REPLACE_ALL", f"Text edit {index} has an invalid replace flag.")

        font_size = raw.get("font_size")
        if font_size is not None:
            if not isinstance(font_size, (int, float)) or isinstance(font_size, bool):
                raise TextEditError("INVALID_FONT_SIZE", f"Text edit {index} has an invalid font size.")
            font_size = float(font_size)
            if not MIN_FONT_SIZE <= font_size <= MAX_FONT_SIZE:
                raise TextEditError(
                    "INVALID_FONT_SIZE",
                    f"Font size must be between {MIN_FONT_SIZE} and {MAX_FONT_SIZE}.",
                )

        color = raw.get("color")
        if color is not None and (not isinstance(color, str) or not _HEX_COLOR_RE.fullmatch(color)):
            raise TextEditError("INVALID_TEXT_COLOR", f"Text edit {index} has an invalid color.")

        font_family = raw.get("font_family")
        if font_family is not None and font_family not in FONT_FAMILIES:
            raise TextEditError(
                "INVALID_FONT_FAMILY",
                f"Text edit {index} uses an unsupported font family.",
            )

        align = raw.get("align") or "left"
        if align not in TEXT_ALIGNMENTS:
            raise TextEditError("INVALID_ALIGNMENT", f"Text edit {index} has an invalid alignment.")

        bold = raw.get("bold")
        italic = raw.get("italic")
        if bold is not None and not isinstance(bold, bool):
            raise TextEditError("INVALID_FONT_STYLE", f"Text edit {index} has an invalid bold flag.")
        if italic is not None and not isinstance(italic, bool):
            raise TextEditError("INVALID_FONT_STYLE", f"Text edit {index} has an invalid italic flag.")

        target_key = (page, find_text.strip())
        if target_key in seen_targets:
            raise TextEditError(
                "AMBIGUOUS_TEXT_EDIT",
                "Only one edit per exact source text is allowed on a page.",
            )
        seen_targets.add(target_key)

        validated.append(
            {
                "page": page,
                "find": find_text,
                "text": text,
                "occurrence": occurrence,
                "replace_all": replace_all,
                "font_size": font_size,
                "color": color,
                "font_family": font_family,
                "bold": bold,
                "italic": italic,
                "align": align,
            }
        )

    return validated


def apply_inplace_operations(
    source_bytes: bytes,
    operations: Any,
    *,
    max_pages: int,
) -> TextEditResult:
    """Rewrite matched text operators and return fresh PDF bytes."""
    reader = _open_reader(source_bytes)
    page_count = len(reader.pages)
    if page_count > max_pages:
        raise TextEditError("TOO_MANY_PAGES", "This document exceeds the page limit for editing.")

    validated = validate_inplace_operations(operations, page_count=page_count)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)

    pending_by_page: dict[int, list[_PendingEdit]] = {}
    for spec in validated:
        pending_by_page.setdefault(spec["page"], []).append(_PendingEdit(spec=spec))

    replaced = 0
    try:
        for page_number, pending in pending_by_page.items():
            page = writer.pages[page_number - 1]
            replaced += _rewrite_page(page, writer, pending)

        for page_number, edits in pending_by_page.items():
            page = writer.pages[page_number - 1]
            for edit in edits:
                if not edit.done and not (edit.spec["replace_all"] and edit.seen > 0):
                    if _page_has_only_unsupported_fonts(page):
                        raise TextEditError(
                            "UNSUPPORTED_TEXT_FONT",
                            (
                                f"This page uses custom or embedded fonts that cannot be rewritten "
                                f"in place. Switch to Overlay with Cover to replace {edit.spec['find']!r}."
                            ),
                        )
                    raise TextEditError(
                        "TEXT_NOT_FOUND",
                        f"Source text {edit.spec['find']!r} was not found as editable text.",
                    )

        output = io.BytesIO()
        writer.write(output)
        writer.close()
    except Exception:
        try:
            writer.close()
        except Exception:  # noqa: BLE001 - best effort
            pass
        raise

    return TextEditResult(
        output_bytes=output.getvalue(),
        page_count=page_count,
        applied_operations=len(validated),
        covered_regions=0,
        replaced_occurrences=replaced,
    )


def _rewrite_page(page: Any, writer: PdfWriter, pending: list[_PendingEdit]) -> int:
    source = page.get_contents()
    if source is None:
        raise TextEditError(
            "UNSUPPORTED_CONTENT_STREAM",
            "A selected page has no editable text operators.",
        )

    content = ContentStream(source, writer)
    output_operations: list[tuple[list[Any], bytes]] = []
    state = _TextState()
    graphics_stack: list[_TextState] = []
    font_cache: dict[str, NameObject] = {}
    replaced = 0

    for operands, operator in content.operations:
        op = bytes(operator).strip()
        original_operands = list(operands)

        if op == b"q":
            graphics_stack.append(replace(state))
            output_operations.append((original_operands, op))
            continue
        if op == b"Q":
            current_tm, current_tlm = state.tm, state.tlm
            if graphics_stack:
                state = graphics_stack.pop()
                state.tm, state.tlm = current_tm, current_tlm
            else:
                state.matrix_reliable = False
            output_operations.append((original_operands, op))
            continue

        if op == b"BT":
            state.tm = IDENTITY
            state.tlm = IDENTITY
            state.matrix_reliable = True
            output_operations.append((original_operands, op))
            continue
        if op == b"Tf":
            if len(original_operands) >= 2:
                state.font_name = original_operands[0]
                state.font_size = _as_float(original_operands[1])
            output_operations.append((original_operands, op))
            continue
        if op == b"rg" and len(original_operands) >= 3:
            state.color = (
                _as_float(original_operands[0]),
                _as_float(original_operands[1]),
                _as_float(original_operands[2]),
            )
        elif op == b"g" and original_operands:
            gray = _as_float(original_operands[0])
            state.color = (gray, gray, gray)
        elif op == b"k" and len(original_operands) >= 4:
            cyan, magenta, yellow, black = (_as_float(item) for item in original_operands[:4])
            state.color = (
                (1.0 - cyan) * (1.0 - black),
                (1.0 - magenta) * (1.0 - black),
                (1.0 - yellow) * (1.0 - black),
            )
        elif op == b"TL" and original_operands:
            state.leading = _as_float(original_operands[0])
        elif op == b"Tc" and original_operands:
            state.char_spacing = _as_float(original_operands[0])
        elif op == b"Tw" and original_operands:
            state.word_spacing = _as_float(original_operands[0])
        elif op == b"Tz" and original_operands:
            state.horiz_scaling = _as_float(original_operands[0])
        elif op == b"Ts" and original_operands:
            state.rise = _as_float(original_operands[0])
        elif op == b"Tm" and len(original_operands) >= 6:
            state.tm = tuple(_as_float(item) for item in original_operands[:6])  # type: ignore[assignment]
            state.tlm = state.tm
            state.matrix_reliable = True
        elif op == b"Td" and len(original_operands) >= 2:
            state.tlm = _translate(state.tlm, _as_float(original_operands[0]), _as_float(original_operands[1]))
            state.tm = state.tlm
            state.matrix_reliable = True
        elif op == b"TD" and len(original_operands) >= 2:
            tx, ty = (_as_float(item) for item in original_operands[:2])
            state.leading = -ty
            state.tlm = _translate(state.tlm, tx, ty)
            state.tm = state.tlm
            state.matrix_reliable = True
        elif op == b"T*":
            state.tlm = _translate(state.tlm, 0.0, -state.leading)
            state.tm = state.tlm
            state.matrix_reliable = True

        if op not in TEXT_SHOW_OPERATORS:
            output_operations.append((original_operands, op))
            continue

        _normalize_text_show(state, output_operations, original_operands, op)
        text, text_operand_index, adjustment_sum, plain_show = _decoded_text(original_operands, op)
        edit = _next_match(pending, text)

        if edit is not None:
            if not state.matrix_reliable:
                raise TextEditError(
                    "UNSUPPORTED_TEXT_STRUCTURE",
                    "Earlier text on this line uses a font or spacing that cannot be measured safely.",
                )
            if not plain_show:
                raise TextEditError(
                    "UNSUPPORTED_TEXT_STRUCTURE",
                    "This line uses kerning adjustments that cannot be rewritten safely.",
                )

            _append_replacement(
                output_operations,
                page,
                writer,
                state,
                edit.spec,
                font_cache,
                text,
            )
            replaced += 1
            if not edit.spec["replace_all"]:
                edit.done = True
            # _append_replacement advances state.tm to the original text end.
            continue

        if op == b"TJ":
            output_operations.append((original_operands, op))
        else:
            output_operations.append(([original_operands[text_operand_index]], b"Tj"))

        # Track the PDF's own text advance so a later match on the same line is
        # rewritten at the correct position instead of overwriting the line.
        advance = _try_text_advance(page, state, text, adjustment_sum)
        if advance is None:
            state.matrix_reliable = False
        else:
            state.tm = _translate(state.tm, advance, 0.0)

    content.operations = output_operations
    page.replace_contents(content)
    return replaced


def _try_text_advance(
    page: Any,
    state: _TextState,
    text: str,
    adjustment_sum: float,
) -> float | None:
    """Return the horizontal advance of a text-show op, or None if unmeasurable."""
    try:
        base_font = _original_base_font(page, state.font_name)
    except TextEditError:
        return None

    a, b, c, d, _, _ = state.tm
    if not _near(b, 0.0) or not _near(c, 0.0) or a <= 0 or d <= 0:
        return None

    width = measure_text(text, base_font, state.font_size)
    width += len(text) * state.char_spacing
    width += text.count(" ") * state.word_spacing
    width -= (adjustment_sum / 1000.0) * state.font_size
    return width * (state.horiz_scaling / 100.0)


def _normalize_text_show(
    state: _TextState,
    output_operations: list[tuple[list[Any], bytes]],
    operands: list[Any],
    operator: bytes,
) -> list[tuple[list[Any], bytes]]:
    """Normalize `'`/`"` side effects so every text op can be handled as Tj/TJ."""
    emitted: list[tuple[list[Any], bytes]] = []
    if operator == b"'":
        emitted.append(([], b"T*"))
        state.tlm = _translate(state.tlm, 0.0, -state.leading)
        state.tm = state.tlm
        state.matrix_reliable = True
    elif operator == b'"' and len(operands) >= 3:
        emitted.append(([operands[0]], b"Tw"))
        emitted.append(([operands[1]], b"Tc"))
        emitted.append(([], b"T*"))
        state.tlm = _translate(state.tlm, 0.0, -state.leading)
        state.tm = state.tlm
        state.matrix_reliable = True
    output_operations.extend(emitted)
    return emitted


def _decoded_text(operands: list[Any], operator: bytes) -> tuple[str, int, float, bool]:
    """Return text, operand index, TJ adjustment sum, and whether edits are safe.

    TJ numbers are thousandths of text-space adjustment; a positive number moves
    the next glyph left. Edited ops with non-zero adjustments are rejected
    because one replacement string cannot reproduce the original advance.
    """
    if operator == b"TJ":
        if not operands or not isinstance(operands[0], ArrayObject):
            raise TextEditError("UNSUPPORTED_CONTENT_STREAM", "Unsupported TJ text operator.")
        parts: list[str] = []
        adjustment_sum = 0.0
        plain = True
        for item in operands[0]:
            if _is_text_operand(item):
                parts.append(_operand_text(item))
                continue
            try:
                adjustment_sum += float(item)
            except (TypeError, ValueError):
                plain = False
        plain = plain and _near(adjustment_sum, 0.0)
        return "".join(parts), 0, adjustment_sum, plain
    index = 2 if operator == b'"' else 0
    if index >= len(operands):
        raise TextEditError("UNSUPPORTED_CONTENT_STREAM", "Text operator has no string operand.")
    return _operand_text(operands[index]), index, 0.0, True


def _is_text_operand(value: Any) -> bool:
    return isinstance(value, (TextStringObject, ByteStringObject, str))


def _operand_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("latin-1", errors="replace")
    if isinstance(value, ByteStringObject):
        return bytes(value).decode("latin-1", errors="replace")
    return str(value)


def _next_match(pending: list[_PendingEdit], text: str) -> _PendingEdit | None:
    candidate = text.strip()
    for edit in pending:
        if edit.done or edit.spec["find"].strip() != candidate:
            continue
        edit.seen += 1
        if edit.spec["replace_all"] or edit.seen == edit.spec["occurrence"]:
            return edit
    return None


def _append_replacement(
    output: list[tuple[list[Any], bytes]],
    page: Any,
    writer: PdfWriter,
    state: _TextState,
    spec: dict[str, Any],
    font_cache: dict[str, NameObject],
    found_text: str,
) -> None:
    original_base = _original_base_font(page, state.font_name)
    original_family = original_base.split("-", 1)[0]
    if original_family not in FONT_FAMILIES:
        raise TextEditError(
            "UNSUPPORTED_TEXT_FONT",
            "This line uses a font whose advance width cannot be measured safely.",
        )
    original_bold = "Bold" in original_base
    original_italic = "Oblique" in original_base or "Italic" in original_base

    if (
        not _near(state.char_spacing, 0.0)
        or not _near(state.word_spacing, 0.0)
        or not _near(state.horiz_scaling, 100.0)
        or not _near(state.rise, 0.0)
    ):
        raise TextEditError(
            "UNSUPPORTED_TEXT_STRUCTURE",
            "This line uses character spacing or scaling that cannot be rewritten safely.",
        )

    a, b, c, d, _, _ = state.tm
    if not _near(b, 0.0) or not _near(c, 0.0) or a <= 0 or d <= 0:
        raise TextEditError(
            "UNSUPPORTED_TEXT_STRUCTURE",
            "Rotated or skewed text cannot be rewritten safely in place.",
        )

    change_font = (
        spec["font_family"] is not None
        or spec["bold"] is not None
        or spec["italic"] is not None
        or state.font_name is None
    )
    change_size = spec["font_size"] is not None or state.font_name is None
    change_color = spec["color"] is not None

    family = spec["font_family"] or original_family
    bold = spec["bold"] if spec["bold"] is not None else original_bold
    italic = spec["italic"] if spec["italic"] is not None else original_italic
    new_base = resolve_base_font(family, bold=bold, italic=italic)
    new_size = spec["font_size"] if spec["font_size"] is not None else state.font_size
    new_color = _hex_color(spec["color"]) if spec["color"] else state.color

    if change_font:
        font_name = font_cache.get(new_base)
        if font_name is None:
            font_name = _ensure_font_resource(page, writer, new_base)
            font_cache[new_base] = font_name
    else:
        font_name = state.font_name

    if change_font or change_size:
        output.append(([font_name, FloatObject(new_size)], b"Tf"))
    if change_color:
        output.append(([FloatObject(value) for value in new_color], b"rg"))

    old_width = measure_text(found_text, original_base, state.font_size)
    new_width = measure_text(spec["text"], new_base, new_size)
    align = spec["align"] or "left"
    if align == "center":
        dx = (old_width - new_width) / 2
    elif align == "right":
        dx = old_width - new_width
    else:
        dx = 0.0

    # Keep styled text on the page even when the replacement is wider.
    page_width = float(page.mediabox.width)
    start_x = state.tm[4] + dx
    if start_x < 4:
        dx += 4 - start_x
    if start_x + new_width > page_width - 4:
        dx -= start_x + new_width - (page_width - 4)

    if dx:
        output.append(([FloatObject(value) for value in _translate(state.tm, dx, 0.0)], b"Tm"))
    output.append(([TextStringObject(spec["text"])], b"Tj"))

    final_tm = _translate(state.tm, old_width, 0.0)
    output.append(([FloatObject(value) for value in final_tm], b"Tm"))
    state.tm = final_tm
    state.matrix_reliable = True
    if change_font or change_size:
        output.append(([state.font_name or font_name, FloatObject(state.font_size)], b"Tf"))
    if change_color:
        output.append(([FloatObject(value) for value in state.color], b"rg"))


def _ensure_font_resource(page: Any, writer: PdfWriter, base_font: str) -> NameObject:
    resources = page.get("/Resources")
    if resources is None:
        resources = DictionaryObject()
        page[NameObject("/Resources")] = resources
    else:
        resources = resources.get_object()

    fonts = resources.get("/Font")
    if fonts is None:
        fonts = DictionaryObject()
        resources[NameObject("/Font")] = fonts
    else:
        fonts = fonts.get_object()

    for index in range(1, 1000):
        name = f"/PDFMasterFont{index}"
        if name not in fonts:
            break
    else:  # pragma: no cover - practically unreachable
        raise TextEditError("UNSUPPORTED_CONTENT_STREAM", "Too many font resources on this page.")

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject(f"/{base_font}"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    fonts[NameObject(name)] = writer._add_object(font)
    return NameObject(name)


def _page_has_only_unsupported_fonts(page: Any) -> bool:
    """Return True when a page declares fonts, none of which are safe built-in Type1 fonts."""
    resources = page.get("/Resources")
    if resources is None:
        return False
    fonts = resources.get_object().get("/Font")
    if fonts is None:
        return False
    font_dict = fonts.get_object()
    if not font_dict:
        return False
    for font_name in font_dict:
        try:
            _original_base_font(page, NameObject(str(font_name)))
            return False
        except TextEditError:
            continue
    return True


def _original_base_font(page: Any, resource_name: NameObject | None) -> str:
    """Resolve the source font only when its exact advance width is known.

    Embedded subsets, composite fonts, symbol fonts, descriptor-backed fonts,
    and custom /Differences encodings cannot be measured reliably with the
    built-in metrics, so they are rejected instead of silently corrupting text.
    """
    if not isinstance(resource_name, NameObject):
        raise TextEditError(
            "UNSUPPORTED_TEXT_FONT",
            "This line does not declare a measurable PDF font.",
        )

    resources = page.get("/Resources")
    if resources is None:
        raise TextEditError("UNSUPPORTED_TEXT_FONT", "This page has no font resources.")
    fonts = resources.get_object().get("/Font")
    if fonts is None:
        raise TextEditError("UNSUPPORTED_TEXT_FONT", "This page has no font resources.")

    font = fonts.get_object().get(str(resource_name))
    if font is None:
        raise TextEditError(
            "UNSUPPORTED_TEXT_FONT",
            "The font used by this line is not available for safe editing.",
        )

    font_obj = font.get_object()
    if str(font_obj.get("/Subtype", "")) != "/Type1":
        raise TextEditError(
            "UNSUPPORTED_TEXT_FONT",
            "Composite or embedded fonts cannot be rewritten safely in place.",
        )

    raw_base = str(font_obj.get("/BaseFont", ""))
    if is_subset_font(raw_base) or not is_editable_builtin_font(raw_base):
        raise TextEditError(
            "UNSUPPORTED_TEXT_FONT",
            "This line uses an embedded or non-standard font that cannot be measured safely.",
        )
    if font_obj.get("/FontDescriptor") is not None:
        raise TextEditError(
            "UNSUPPORTED_TEXT_FONT",
            "Embedded font descriptors are not supported for in-place editing.",
        )

    encoding = font_obj.get("/Encoding")
    if encoding is not None:
        encoding_obj = encoding.get_object()
        if isinstance(encoding_obj, DictionaryObject) and "/Differences" in encoding_obj:
            raise TextEditError(
                "UNSUPPORTED_TEXT_FONT",
                "Custom font encodings cannot be rewritten safely in place.",
            )
        if isinstance(encoding_obj, NameObject) and str(encoding_obj) not in {
            "/WinAnsiEncoding",
            "/StandardEncoding",
            "/MacRomanEncoding",
        }:
            raise TextEditError(
                "UNSUPPORTED_TEXT_FONT",
                "This font encoding is not supported for in-place editing.",
            )

    return normalize_base_font(raw_base)


def _near(value: float, target: float) -> bool:
    return abs(value - target) <= 1e-4


def _hex_color(value: str) -> Color:
    return (
        int(value[1:3], 16) / 255,
        int(value[3:5], 16) / 255,
        int(value[5:7], 16) / 255,
    )


def _translate(matrix: Matrix, tx: float, ty: float) -> Matrix:
    a, b, c, d, e, f = matrix
    return (a, b, c, d, e + tx * a + ty * c, f + tx * b + ty * d)


def _as_float(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise TextEditError(
            "UNSUPPORTED_CONTENT_STREAM",
            "A selected page uses text operators that cannot be edited safely.",
        ) from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise TextEditError("UNSUPPORTED_CONTENT_STREAM", "Invalid number in page content.")
    return number
