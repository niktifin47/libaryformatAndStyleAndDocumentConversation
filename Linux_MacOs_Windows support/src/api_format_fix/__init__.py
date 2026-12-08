"""Public API for extracting, inspecting, and restyling document text."""

__version__ = "0.2.0"

from .color import OklchColor, OklchPalette
from .errors import (
    ApiFormatFixError,
    DocumentParseError,
    InvalidOptionError,
    MissingDependencyError,
    ResourceLimitError,
    UnsupportedFormatError,
)
from .models import (
    COLOR_SCHEMES,
    FONT_FAMILIES,
    PRESETS,
    ColorScheme,
    Document,
    DocumentBlock,
    FormatCapability,
    ResourceLimits,
    Template,
)
from .parser import parse_html, parse_markdown, parse_rst, parse_tex
from .renderer import (
    SUPPORTED_INPUT_FORMATS,
    SUPPORTED_OUTPUT_FORMATS,
    format_content,
    format_file,
    get_format_capabilities,
    inspect_file,
    render_document,
)
from .security import (
    HiddenCharacterFinding,
    inspect_document,
    remove_suspicious_characters,
)

__all__ = [
    "COLOR_SCHEMES",
    "FONT_FAMILIES",
    "PRESETS",
    "SUPPORTED_INPUT_FORMATS",
    "SUPPORTED_OUTPUT_FORMATS",
    "ApiFormatFixError",
    "ColorScheme",
    "Document",
    "DocumentBlock",
    "DocumentParseError",
    "FormatCapability",
    "HiddenCharacterFinding",
    "InvalidOptionError",
    "MissingDependencyError",
    "OklchColor",
    "OklchPalette",
    "ResourceLimitError",
    "ResourceLimits",
    "Template",
    "UnsupportedFormatError",
    "__version__",
    "format_content",
    "format_file",
    "get_format_capabilities",
    "inspect_document",
    "inspect_file",
    "parse_html",
    "parse_markdown",
    "parse_rst",
    "parse_tex",
    "remove_suspicious_characters",
    "render_document",
]
