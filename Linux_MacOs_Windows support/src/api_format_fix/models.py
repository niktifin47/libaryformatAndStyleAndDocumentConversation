from collections.abc import Mapping
from colorsys import hls_to_rgb
from dataclasses import dataclass
from types import MappingProxyType

from .errors import InvalidOptionError


@dataclass(frozen=True)
class ColorScheme:
    """Named six-digit hexadecimal colors for document styling."""

    name: str
    text: str
    heading: str
    accent: str
    background: str = "#ffffff"


@dataclass(frozen=True)
class FormatCapability:
    """Read/write support and the optional Python extra required for each operation."""

    extension: str
    can_read: bool
    can_write: bool
    read_extra: str | None = None
    write_extra: str | None = None


@dataclass(frozen=True)
class ResourceLimits:
    """Optional limits on input bytes, extracted text, PDF pages, and archive expansion.

    Set individual limits to positive integers. None means no caller-supplied limit;
    built-in parser safeguards still apply. These limits are not a sandbox.
    """

    max_input_bytes: int | None = None
    max_pdf_pages: int | None = None
    max_text_chars: int | None = None
    max_decompressed_bytes: int | None = None
    max_total_decompressed_bytes: int | None = None

    def __post_init__(self) -> None:
        for name in (
            "max_input_bytes",
            "max_pdf_pages",
            "max_text_chars",
            "max_decompressed_bytes",
            "max_total_decompressed_bytes",
        ):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise InvalidOptionError(f"{name} must be a positive integer when set.")


@dataclass(frozen=True)
class Template:
    """Named styling preset with font sizes in points and a default color scheme."""

    name: str
    font_family: str
    font_size_pt: float
    heading_size_pt: float
    color_scheme: str


@dataclass(frozen=True)
class DocumentBlock:
    """A parsed heading, paragraph, or list item with optional numbering metadata."""

    kind: str
    text: str
    list_group: str | None = None
    list_start: int | None = None


@dataclass(frozen=True)
class Document:
    """An ordered collection of extracted text blocks."""

    blocks: tuple[DocumentBlock, ...]


PRESETS = {
    "formal": Template(
        name="formal",
        font_family="Times New Roman",
        font_size_pt=11,
        heading_size_pt=16,
        color_scheme="navy",
    ),
    "friendly": Template(
        name="friendly",
        font_family="Arial",
        font_size_pt=11,
        heading_size_pt=16,
        color_scheme="teal",
    ),
}

_BUILTIN_COLOR_SCHEMES = {
    "navy": ColorScheme(
        name="navy",
        text="#202124",
        heading="#17365d",
        accent="#345f8c",
    ),
    "teal": ColorScheme(
        name="teal",
        text="#263238",
        heading="#00695c",
        accent="#ef6c57",
    ),
}


FONT_FAMILIES = (
    "Alegreya",
    "Arial",
    "Atkinson Hyperlegible",
    "Carlito",
    "DejaVu Sans",
    "Fira Sans",
    "IBM Plex Sans",
    "Inter",
    "Lato",
    "Liberation Sans",
    "Merriweather",
    "Montserrat",
    "Noto Sans",
    "Noto Serif",
    "Nunito",
    "Open Sans",
    "PT Sans",
    "Poppins",
    "Roboto",
    "Source Sans 3",
    "Source Serif 4",
    "Times New Roman",
    "Ubuntu",
)


def _spectrum_color(hue: float, lightness: float) -> str:
    red, green, blue = hls_to_rgb(hue, lightness, 0.62)
    return f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"


def _build_color_schemes() -> Mapping[str, ColorScheme]:
    schemes = dict(_BUILTIN_COLOR_SCHEMES)
    for index in range(100):
        hue = index / 100
        name = f"spectrum-{index + 1:03}"
        schemes[name] = ColorScheme(
            name=name,
            text="#202124",
            heading=_spectrum_color(hue, 0.28),
            accent=_spectrum_color((hue + 0.11) % 1, 0.28),
        )
    return MappingProxyType(schemes)


COLOR_SCHEMES = _build_color_schemes()
