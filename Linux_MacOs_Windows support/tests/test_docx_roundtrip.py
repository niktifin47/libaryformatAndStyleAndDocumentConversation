from pathlib import Path

from api_format_fix import format_content


def test_docx_headings_and_lists_round_trip_through_docx_and_html():
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "docx-roundtrip.md"
    source = fixture.read_text(encoding="utf-8")
    first_docx = format_content(source, ".md", ".docx")
    second_docx = format_content(first_docx, ".docx", ".docx")

    assert format_content(second_docx, ".docx", ".md") == source
    html = format_content(second_docx, ".docx", ".html")
    assert "<h1>Summary</h1>" in html
    assert "<ul>\n<li>Bullet item</li>\n</ul>" in html
    assert "<ol>\n<li>First item</li>\n<li>Second item</li>\n</ol>" in html
