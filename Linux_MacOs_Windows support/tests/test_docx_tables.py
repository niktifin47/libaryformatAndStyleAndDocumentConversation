from io import BytesIO

from docx import Document

from api_format_fix import format_content


def test_docx_table_cells_are_extracted_as_paragraphs_in_row_order():
    document = Document()
    table = document.add_table(rows=2, cols=2)
    for cell, text in zip(table.rows[0].cells, ("Name", "Role"), strict=True):
        cell.text = text
    for cell, text in zip(table.rows[1].cells, ("Ada", "Engineer"), strict=True):
        cell.text = text
    source = BytesIO()
    document.save(source)

    markdown = format_content(source.getvalue(), ".docx", ".md")

    assert markdown == "Name\n\nRole\n\nAda\n\nEngineer\n"
