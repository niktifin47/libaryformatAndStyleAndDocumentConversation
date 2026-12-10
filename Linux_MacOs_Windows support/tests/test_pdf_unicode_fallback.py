from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from api_format_fix import format_content


def test_shared_pdf_unicode_golden_text_round_trips():
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "pdf-unicode.txt"
    source = fixture.read_text(encoding="utf-8").strip()
    pdf = format_content(source, ".md", ".pdf")
    extracted = PdfReader(BytesIO(pdf)).pages[0].extract_text().strip()

    assert extracted == source


def test_builtin_reportlab_fonts_replace_cjk_cyrillic_and_emoji_glyphs():
    source = "CJK 世界 | Cyrillic Привет | emoji 😀"
    pdf = format_content(source, ".md", ".pdf")
    extracted = PdfReader(BytesIO(pdf)).pages[0].extract_text().rstrip("\n")

    assert extracted == "CJK ■■ | Cyrillic ■■■■■■ | emoji ■"
