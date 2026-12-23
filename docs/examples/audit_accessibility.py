"""Runnable example for the Python output probes in docs/ACCESSIBILITY.md."""

import argparse
from io import BytesIO
from pathlib import Path

from api_format_fix import ColorScheme, OklchColor, OklchPalette, format_content
from api_format_fix.models import COLOR_SCHEMES
from docx import Document
from pypdf import PdfReader

STRUCTURE = """# Audit title

## Section

- Bullet one
- Bullet two

3. Ordered one
4. Ordered two

**Accent** and `code`.

1. Restarted

#### Skipped level
"""

LIGHT_ON_DARK = ColorScheme("light-on-dark", "#ffffff", "#eeeeee", "#dddddd", "#111111")


def luminance(color: str) -> float:
    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(int(color[i : i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(foreground: str, background: str) -> float:
    dark, light = sorted((luminance(foreground), luminance(background)))
    return (light + 0.05) / (dark + 0.05)


def palette_report(label: str, schemes: list[ColorScheme], background: str | None = None) -> None:
    print(label)
    for role in ("text", "heading", "accent"):
        ratios = sorted(
            (contrast(getattr(scheme, role), background or scheme.background), scheme.name)
            for scheme in schemes
        )
        lowest, name = ratios[0]
        below = [name for ratio, name in ratios if ratio < 4.5]
        print(f"  {role}: min {lowest:.4f} ({name}); below 4.5: {', '.join(below) or 'none'}")


def audit_palettes() -> None:
    palette_report("Built-in sRGB palettes", list(COLOR_SCHEMES.values()))
    palette = OklchPalette(
        "custom",
        OklchColor(0.25, 0.02, 250),
        OklchColor(0.5, 0.1, 30),
        OklchColor(0.7, 0.1, 180),
    )
    for strength in (0, 0.5, 1):
        scheme = palette.harmonize(reference_hue=30, strength=strength).to_color_scheme()
        print(f"  sRGB: {scheme.text}, {scheme.heading}, {scheme.accent} on {scheme.background}")
        palette_report(f"OKLCH example, strength {strength}", [scheme])
    palette_report("Dark theme on screen", [LIGHT_ON_DARK])
    palette_report("Dark theme with white paper substituted", [LIGHT_ON_DARK], "#ffffff")


def audit_outputs(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    html = format_content(STRUCTURE, ".md", ".html", color_scheme=LIGHT_ON_DARK)
    french = format_content('<html lang="fr"><h1>Bonjour</h1></html>', ".html", ".html")
    nested = format_content("<ul><li>Outer<ul><li>Inner</li></ul></li></ul>", ".html", ".html")
    print(f"French input: {french.splitlines()[1]}")
    print(f"Nested HTML input, output body:{nested.partition('<body>')[2].partition('</body>')[0]}")
    (destination / "structure.html").write_text(html, encoding="utf-8")

    docx = format_content(STRUCTURE, ".md", ".docx")
    (destination / "structure.docx").write_bytes(docx)
    paragraphs = Document(BytesIO(docx)).paragraphs
    print("DOCX styles:", [(paragraph.style.name, paragraph.text) for paragraph in paragraphs])

    repeated = "\n\n".join(f"Body line {i:03d}." for i in range(120))
    pdf_source = f"{STRUCTURE}\n{repeated}\n\n## Final heading\n\nLast text.\n"
    pdf = format_content(pdf_source, ".md", ".pdf", color_scheme=LIGHT_ON_DARK)
    (destination / "reading-order.pdf").write_bytes(pdf)
    reader = PdfReader(BytesIO(pdf))
    pages = [page.extract_text() for page in reader.pages]
    lines = "\n".join(pages).splitlines()
    markers = [
        "Audit title", "Section", "• Bullet one", "• Bullet two",
        "1. Ordered one", "2. Ordered two", "Accent and `code`.",
        "1. Restarted", "Skipped level",
    ]
    markers.extend(f"Body line {i:03d}." for i in range(120))
    markers.extend(["Final heading", "Last text."])
    assert len(pages) > 1
    expected = set(markers)
    assert [line for line in lines if line in expected] == markers, "PDF text order changed"
    print("PDF pages:", len(pages))
    print("PDF extracted markers in expected order:", len(markers))
    print("PDF catalog:", sorted(reader.root_object))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="directory for generated sample documents")
    args = parser.parse_args()
    audit_palettes()
    audit_outputs(args.destination)


if __name__ == "__main__":
    main()
