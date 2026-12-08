from io import BytesIO

from docx import Document
from docx.oxml import parse_xml

from api_format_fix import format_content


def test_docx_image_alt_text_is_not_extracted():
    document = Document()
    document.add_paragraph("Before")
    image = parse_xml(
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        '<w:drawing><wp:inline><wp:docPr id="1" name="image" descr="Hidden alt text"/>'
        "</wp:inline></w:drawing></w:r>"
    )
    document.paragraphs[0]._p.append(image)
    document.add_paragraph("After")
    source = BytesIO()
    document.save(source)

    markdown = format_content(source.getvalue(), ".docx", ".md")

    assert markdown == "Before\n\nAfter\n"
