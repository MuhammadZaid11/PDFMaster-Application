"""Shared font helpers for safe PDF text editing.

Only PDF built-in fonts are used. They need no embedding, work in every viewer,
and keep generated versions small and predictable.
"""

from reportlab.pdfbase.pdfmetrics import stringWidth

FONT_FAMILIES = ("Helvetica", "Times", "Courier")
TEXT_ALIGNMENTS = ("left", "center", "right")

# The 14 PDF base fonts. Only the non-symbol ones we can safely measure are
# allowed for true in-place rewriting. Embedded subsets are explicitly rejected.
BUILTIN_BASE_FONTS = frozenset(
    {
        "Helvetica",
        "Helvetica-Bold",
        "Helvetica-Oblique",
        "Helvetica-BoldOblique",
        "Times-Roman",
        "Times-Bold",
        "Times-Italic",
        "Times-BoldItalic",
        "Courier",
        "Courier-Bold",
        "Courier-Oblique",
        "Courier-BoldOblique",
        "Symbol",
        "ZapfDingbats",
    }
)
EDITABLE_BASE_FONTS = frozenset(
    name for name in BUILTIN_BASE_FONTS if not name.startswith(("Symbol", "ZapfDingbats"))
)

_BASE_FONTS: dict[str, dict[tuple[bool, bool], str]] = {
    "Helvetica": {
        (False, False): "Helvetica",
        (True, False): "Helvetica-Bold",
        (False, True): "Helvetica-Oblique",
        (True, True): "Helvetica-BoldOblique",
    },
    "Times": {
        (False, False): "Times-Roman",
        (True, False): "Times-Bold",
        (False, True): "Times-Italic",
        (True, True): "Times-BoldItalic",
    },
    "Courier": {
        (False, False): "Courier",
        (True, False): "Courier-Bold",
        (False, True): "Courier-Oblique",
        (True, True): "Courier-BoldOblique",
    },
}


def resolve_base_font(family: str, *, bold: bool, italic: bool) -> str:
    """Map a UI font family and style flags to a built-in PDF base font."""
    return _BASE_FONTS.get(family, _BASE_FONTS["Helvetica"])[(bool(bold), bool(italic))]


def normalize_base_font(name: str | None) -> str:
    """Normalize a PDF /BaseFont value to a reportlab font name."""
    if not name:
        return "Helvetica"
    clean = str(name).lstrip("/")
    if "+" in clean:
        clean = clean.split("+", 1)[1]
    return clean or "Helvetica"


def is_subset_font(name: str | None) -> bool:
    """True when /BaseFont has an embedded subset prefix such as /ABCDEF+Helvetica."""
    return "+" in str(name or "").lstrip("/")


def is_editable_builtin_font(name: str | None) -> bool:
    """True only for a plain, measurable PDF base font with no embedded subset."""
    return not is_subset_font(name) and normalize_base_font(name) in EDITABLE_BASE_FONTS


def measure_text(text: str, base_font: str, font_size: float) -> float:
    """Measure text in PDF points using built-in font metrics."""
    try:
        return float(stringWidth(text, base_font, font_size))
    except Exception:  # noqa: BLE001 - fall back to a safe built-in metric
        return float(stringWidth(text, "Helvetica", font_size))
