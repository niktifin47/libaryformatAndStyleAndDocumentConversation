import json
from pathlib import Path

from .models import ColorScheme, Template
from .renderer import _resolve_template

PREVIEW = "# Theme preview\n\nA paragraph with **emphasis**.\n\n- First item\n- Second item\n"


def _section(value: object, name: str, allowed: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or value.keys() - allowed:
        raise ValueError(f"{name} must be an object with fields: {', '.join(sorted(allowed))}.")
    return value


def _string(values: dict[str, object], field: str, default: str | None = None) -> str:
    value = values.get(field, default)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string.")
    return value


def _size(values: dict[str, object], field: str) -> float:
    value = values.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field} must be a number.")
    try:
        return float(value)
    except OverflowError as error:
        raise ValueError(f"{field} is too large.") from error


def load_style(path: Path) -> tuple[str | Template, ColorScheme | None]:
    try:
        data = _section(json.loads(path.read_text(encoding="utf-8")), "Configuration", {
            "template", "colorScheme",
        })
        if not data:
            raise ValueError("Configuration must define template or colorScheme.")
        template: str | Template = "formal"
        colors = None
        if "template" in data:
            fields = _section(data["template"], "template", {
                "fontFamily", "fontSizePt", "headingSizePt", "colorScheme",
            })
            template = Template(
                "custom", _string(fields, "fontFamily"), _size(fields, "fontSizePt"),
                _size(fields, "headingSizePt"), _string(fields, "colorScheme", "navy"),
            )
            _resolve_template(template, None)
        if "colorScheme" in data:
            fields = _section(data["colorScheme"], "colorScheme", {
                "text", "heading", "accent", "background",
            })
            colors = ColorScheme(
                "custom", _string(fields, "text"), _string(fields, "heading"),
                _string(fields, "accent"), _string(fields, "background", "#ffffff"),
            )
            _resolve_template(template, colors)
        return template, colors
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid style configuration {str(path)!r}: {error}") from error
