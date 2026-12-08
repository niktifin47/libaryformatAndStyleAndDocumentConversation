from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from api_format_fix import ColorScheme, Template, format_content

NAMESPACES = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def test_docx_preserves_custom_font_size_and_color_styles():
    template = Template("custom", "Inter", 12.5, 18, "custom")
    colors = ColorScheme("custom", "#112233", "#445566", "#778899")
    data = format_content("# Heading\n\n**Strong**", ".md", ".docx", preset=template, color_scheme=colors)

    with ZipFile(BytesIO(data)) as archive:
        styles = ElementTree.fromstring(archive.read("word/styles.xml"))
        document = ElementTree.fromstring(archive.read("word/document.xml"))

    normal = styles.find(".//w:style[@w:styleId='Normal']/w:rPr", NAMESPACES)
    heading = styles.find(".//w:style[@w:styleId='Heading1']/w:rPr", NAMESPACES)
    assert normal is not None
    assert heading is not None
    assert normal.find("w:rFonts", NAMESPACES).get(
        f"{{{NAMESPACES['w']}}}ascii"
    ) == "Inter"
    assert normal.find("w:sz", NAMESPACES).get(f"{{{NAMESPACES['w']}}}val") == "25"
    assert normal.find("w:color", NAMESPACES).get(f"{{{NAMESPACES['w']}}}val") == "112233"
    assert heading.find("w:sz", NAMESPACES).get(f"{{{NAMESPACES['w']}}}val") == "36"
    assert heading.find("w:color", NAMESPACES).get(f"{{{NAMESPACES['w']}}}val") == "445566"
    assert document.find(".//w:rPr/w:color[@w:val='778899']", NAMESPACES) is not None
