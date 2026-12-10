from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from api_format_fix import format_content


def test_rtl_text_is_preserved_in_text_html_and_docx_outputs():
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "rtl.txt"
    source = fixture.read_text(encoding="utf-8").strip()

    assert format_content(source, ".md", ".md") == f"{source}\n"
    assert f"<p>{source}</p>" in format_content(source, ".md", ".html")
    docx = format_content(source, ".md", ".docx")
    assert format_content(docx, ".docx", ".md") == f"{source}\n"


def test_builtin_reportlab_fonts_replace_unsupported_rtl_glyphs():
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "rtl.txt"
    source = fixture.read_text(encoding="utf-8").strip()
    pdf = format_content(source, ".md", ".pdf")
    extracted = PdfReader(BytesIO(pdf)).pages[0].extract_text().rstrip("\n")

    assert extracted == "■■■■■ ■■■■■■■"
