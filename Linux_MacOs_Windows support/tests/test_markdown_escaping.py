from io import BytesIO
from pathlib import Path

from docx import Document

from api_format_fix import format_content, format_file


def test_non_markdown_input_escapes_markup_punctuation_in_markdown_output(tmp_path):
    fixture = Path(__file__).resolve().parents[2] / "test-fixtures" / "markdown-escaping.txt"
    source = fixture.read_text(encoding="utf-8").strip()
    document = Document()
    document.add_paragraph(source)
    data = BytesIO()
    document.save(data)

    markdown = format_content(data.getvalue(), ".docx", ".md")

    assert markdown == r"\*literal\* \<tag\> \& value" + "\n"

    input_path = tmp_path / "source.docx"
    output_path = tmp_path / "source.md"
    input_path.write_bytes(data.getvalue())
    format_file(input_path, output_path)
    assert output_path.read_text(encoding="utf-8") == markdown

    unnamed_path = tmp_path / "upload.md"
    unnamed_path.write_bytes(data.getvalue())
    format_file(unnamed_path, output_path, input_format="docx")
    assert output_path.read_text(encoding="utf-8") == markdown


def test_markdown_input_keeps_its_existing_markup():
    assert format_content("*intentional*", ".md", ".md") == "*intentional*\n"
