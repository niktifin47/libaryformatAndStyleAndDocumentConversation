import json
from pathlib import Path

from api_format_fix import format_content


def test_combining_marks_and_zwj_sequences_survive_text_html_and_docx():
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "unicode-sequences.json"
    text = json.loads(fixture.read_text(encoding="utf-8"))["text"]

    markdown = format_content(text, ".txt", ".md")
    assert text in markdown

    html = format_content(text, ".txt", ".html")
    assert text in html

    docx = format_content(text, ".txt", ".docx")
    assert text in format_content(docx, ".docx", ".md")
