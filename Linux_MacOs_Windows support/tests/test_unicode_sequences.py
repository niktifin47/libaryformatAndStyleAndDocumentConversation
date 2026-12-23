import json
from pathlib import Path

from api_format_fix import format_content


def test_international_text_survives_text_html_and_docx_in_logical_order():
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "unicode-sequences.json"
    cases = json.loads(fixture.read_text(encoding="utf-8"))

    for label, text in cases.items():
        source = text.encode("utf-8")
        assert format_content(source, ".txt", ".md") == f"{text}\n", label
        assert f"<p>{text}</p>" in format_content(source, ".txt", ".html"), label

        docx = format_content(source, ".txt", ".docx")
        assert format_content(docx, ".docx", ".md") == f"{text}\n", label
