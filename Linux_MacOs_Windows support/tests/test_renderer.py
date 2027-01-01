import builtins
import inspect
import json
import os
import random
import subprocess
import sys
import textwrap
import time
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

import api_format_fix
from api_format_fix import (
    COLOR_SCHEMES,
    FONT_FAMILIES,
    SUPPORTED_INPUT_FORMATS,
    SUPPORTED_OUTPUT_FORMATS,
    ApiFormatFixError,
    ColorScheme,
    DocumentParseError,
    FormatCapability,
    InvalidOptionError,
    MissingDependencyError,
    ResourceLimitError,
    ResourceLimits,
    Template,
    UnsupportedFormatError,
    format_content,
    format_file,
    get_format_capabilities,
    inspect_document,
    parse_markdown,
    remove_suspicious_characters,
)


def _hostile_inputs() -> dict[str, int | str]:
    path = Path(__file__).resolve().parents[2] / "test-fixtures" / "hostile-inputs.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _cross_platform_contract() -> dict[str, object]:
    path = Path(__file__).resolve().parents[2] / "test-fixtures" / "cross-platform-contract.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_format_capabilities_describe_supported_operations_and_extras():
    capabilities = get_format_capabilities()

    assert SUPPORTED_INPUT_FORMATS == frozenset(
        {".md", ".cv", ".txt", ".html", ".rst", ".tex", ".rtf", ".odt", ".docx", ".pdf"}
    )
    assert SUPPORTED_OUTPUT_FORMATS == frozenset(
        {".md", ".cv", ".html", ".docx", ".pdf"}
    )
    assert capabilities[".txt"] == FormatCapability(".txt", can_read=True, can_write=False)
    assert capabilities[".html"] == FormatCapability(".html", can_read=True, can_write=True)
    assert capabilities[".docx"] == FormatCapability(
        ".docx", can_read=True, can_write=True, read_extra="docx", write_extra="docx"
    )
    assert capabilities[".pdf"] == FormatCapability(
        ".pdf", can_read=True, can_write=True, read_extra="pdf", write_extra="pdf"
    )
    assert capabilities[".rtf"].read_extra == "rtf"
    assert capabilities[".odt"].read_extra == "odt"
    with pytest.raises(TypeError):
        capabilities[".custom"] = FormatCapability(".custom", can_read=True, can_write=True)


def test_public_exports_and_signature_parameters_are_stable():
    assert set(api_format_fix.__all__) == {
        "COLOR_SCHEMES",
        "FONT_FAMILIES",
        "PRESETS",
        "SUPPORTED_INPUT_FORMATS",
        "SUPPORTED_OUTPUT_FORMATS",
        "ApiFormatFixError",
        "ColorScheme",
        "Document",
        "DocumentBlock",
        "DocumentParseError",
        "FormatCapability",
        "HiddenCharacterFinding",
        "InvalidOptionError",
        "MissingDependencyError",
        "OklchColor",
        "OklchPalette",
        "ResourceLimitError",
        "ResourceLimits",
        "Template",
        "UnsupportedFormatError",
        "__version__",
        "format_content",
        "format_file",
        "get_format_capabilities",
        "inspect_document",
        "inspect_file",
        "parse_html",
        "parse_markdown",
        "parse_rst",
        "parse_tex",
        "remove_suspicious_characters",
        "render_document",
    }
    expected_parameters = {
        "format_content": [
            "input_data",
            "input_format",
            "output_format",
            "preset",
            "color_scheme",
            "font_family",
            "remove_hidden_characters",
            "resource_limits",
        ],
        "format_file": [
            "input_path",
            "output_path",
            "preset",
            "color_scheme",
            "font_family",
            "remove_hidden_characters",
            "resource_limits",
            "input_format",
            "output_format",
        ],
        "get_format_capabilities": [],
        "inspect_file": ["path", "resource_limits", "input_format"],
        "render_document": [
            "document",
            "output_format",
            "preset",
            "color_scheme",
            "font_family",
        ],
    }
    for name, parameters in expected_parameters.items():
        assert list(inspect.signature(getattr(api_format_fix, name)).parameters) == parameters


def test_shared_capabilities_match_cross_platform_contract():
    contract = _cross_platform_contract()
    capabilities = get_format_capabilities()

    for expected in contract["sharedCapabilities"]:
        actual = capabilities[expected["extension"]]
        assert actual.can_read is expected["canRead"]
        assert actual.can_write is expected["canWrite"]


def test_shared_conversion_fixtures_match_expected_markdown():
    for case in _cross_platform_contract()["conversions"]:
        for data in (case["input"], case["input"].encode("utf-8")):
            assert format_content(data, case["inputFormat"], case["outputFormat"]) == (
                case["expected"]
            ), case["name"]


@pytest.mark.parametrize(
    "case", _cross_platform_contract()["malformedInputs"], ids=lambda case: case["name"]
)
def test_shared_malformed_inputs_report_parse_errors(case):
    with pytest.raises(DocumentParseError) as error:
        format_content(bytes(case["bytes"]), case["inputFormat"], ".md")
    assert str(error.value).startswith(case["diagnosticPrefix"])


def test_shared_hidden_character_inspection_and_cleanup():
    case = _cross_platform_contract()["hiddenCharacters"]
    findings = inspect_document(parse_markdown(case["input"]))
    assert [
        {"blockIndex": item.block_index, "offset": item.offset, "codepoint": item.codepoint}
        for item in findings
    ] == case["findings"]
    with pytest.warns(UserWarning, match="Text is preserved"):
        assert format_content(case["input"], ".md", ".md") == case["input"] + "\n"
    with pytest.warns(UserWarning, match="suspicious invisible/control character"):
        assert format_content(
            case["input"], ".md", ".md", remove_hidden_characters=True
        ) == case["cleaned"]


def test_rtf_cases_match_cross_platform_contract():
    for case in _cross_platform_contract()["rtfCases"]:
        assert format_content(case["input"].encode("ascii"), ".rtf", ".md") == case["expected"], (
            case["name"]
        )


@pytest.fixture(scope="module")
def extraction_fidelity():
    path = Path(__file__).resolve().parents[2] / "test-fixtures" / "extraction-fidelity.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("input_format", ["docx", "odt", "rtf", "pdf"])
def test_extraction_fidelity(input_format, extraction_fidelity):
    fixture = extraction_fidelity
    expected = fixture.get(f"{input_format}Markdown")
    if input_format in {"docx", "odt"}:
        archive = BytesIO()
        with ZipFile(archive, "w") as output:
            for name, value in fixture[f"{input_format}Entries"].items():
                output.writestr(name, "\n".join(value) if isinstance(value, list) else value)
        source = archive.getvalue()
    elif input_format == "rtf":
        source = fixture["rtfInput"].encode("ascii")
    else:
        source = "\n".join(fixture["pdfLines"]).encode("ascii")

    markdown = format_content(source, f".{input_format}", ".md")
    if input_format == "docx":
        assert markdown == expected["python"]
        html = format_content(source, ".docx", ".html")
        assert "<p>Visible link label</p>" in html
        assert "https://example.invalid/destination" not in html
    elif input_format == "pdf":
        assert markdown.split() == fixture["pdfWords"]
    else:
        assert markdown == expected


def test_public_errors_have_shared_base_and_preserve_builtin_compatibility():
    assert issubclass(DocumentParseError, ApiFormatFixError)
    assert issubclass(DocumentParseError, ValueError)
    assert issubclass(ResourceLimitError, ApiFormatFixError)
    assert issubclass(ResourceLimitError, ValueError)
    assert issubclass(UnsupportedFormatError, ValueError)
    assert issubclass(InvalidOptionError, ValueError)
    assert issubclass(MissingDependencyError, ImportError)


def test_missing_dependency_error_names_optional_package(monkeypatch):
    original_import = builtins.__import__

    def import_without_docx(name, *args, **kwargs):
        if name == "docx":
            raise ImportError("dependency is unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_docx)
    with pytest.raises(MissingDependencyError, match="Reading DOCX requires") as error:
        format_content(b"not a DOCX", ".docx", ".md")

    assert isinstance(error.value, ApiFormatFixError)
    assert isinstance(error.value, ImportError)
    assert error.value.package_name == "python-docx"


def test_builtin_fonts_and_palettes_can_be_selected():
    assert len(set(FONT_FAMILIES) - {"Arial", "Times New Roman"}) >= 20
    assert len(COLOR_SCHEMES) >= 102
    palettes = [COLOR_SCHEMES[f"spectrum-{index:03}"] for index in range(1, 101)]
    assert len({(palette.heading, palette.accent) for palette in palettes}) == 100

    def white_contrast(hex_color: str) -> float:
        rgb = [int(hex_color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
            for channel in rgb
        ]
        luminance = sum(weight * channel for weight, channel in zip((0.2126, 0.7152, 0.0722), linear))
        return 1.05 / (luminance + 0.05)

    assert min(
        white_contrast(color)
        for palette in palettes
        for color in (palette.heading, palette.accent)
    ) >= 4.5

    source = "# Styled"

    rendered = format_content(
        source,
        ".md",
        ".html",
        color_scheme="spectrum-100",
        font_family="Inter",
    )

    assert "font-family: Inter" in rendered
    assert COLOR_SCHEMES["spectrum-100"].heading in rendered


def test_extended_text_formats_extract_content():
    html = format_content(
        "<h1>Visible</h1><script>hidden()</script><p>Text &amp; more</p>", ".html", ".md"
    )
    rst = format_content("Title\n=====\n\nParagraph", ".rst", ".md")
    tex = format_content(
        r"\section{Title}" + "\n" + r"\textbf{Paragraph}", ".tex", ".md"
    )

    assert html == "# Visible\n\nText \\& more\n"
    assert rst == "# Title\n\nParagraph\n"
    assert tex == "# Title\n\nParagraph\n"


def test_rtf_and_odt_inputs_extract_text(tmp_path: Path):
    from odf.opendocument import OpenDocumentText
    from odf.text import H, P

    rtf = format_content(b"{\\rtf1\\ansi {\\b Bold} text\\par}", ".rtf", ".md")
    odt_path = tmp_path / "input.odt"
    odt_document = OpenDocumentText()
    heading = H(outlinelevel="1")
    heading.addText("ODT title")
    deep_heading = H(outlinelevel="9")
    deep_heading.addText("Deep title")
    paragraph = P()
    paragraph.addText("ODT text")
    odt_document.text.addElement(heading)
    odt_document.text.addElement(deep_heading)
    odt_document.text.addElement(paragraph)
    odt_document.save(str(odt_path))

    rendered = format_content(odt_path.read_bytes(), ".odt", ".md")

    assert "Bold text" in rtf
    assert rendered == "# ODT title\n\n###### Deep title\n\nODT text\n"


def test_odt_whitespace_expansion_is_bounded_and_preserves_tabs():
    from odf.opendocument import OpenDocumentText
    from odf.text import P, S, Tab

    odt_document = OpenDocumentText()
    paragraph = P()
    paragraph.addText("before")
    paragraph.addElement(S(c=1001))
    paragraph.addText("after")
    paragraph.addElement(Tab())
    paragraph.addText("last")
    odt_document.text.addElement(paragraph)
    source = BytesIO()
    odt_document.save(source)

    rendered = format_content(source.getvalue(), ".odt", ".md")

    assert rendered == f"before{' ' * 1000}after\tlast\n"


def test_odt_nested_whitespace_with_archive_resource_limits():
    from zipfile import ZipFile

    from odf.opendocument import OpenDocumentText
    from odf.text import LineBreak, P, S, Span, Tab

    document = OpenDocumentText()
    paragraph = P()
    paragraph.addText("a")
    span = Span()
    span.addText("b")
    paragraph.addElement(span)
    paragraph.addElement(S(c=3))
    paragraph.addText("c")
    paragraph.addElement(Tab())
    paragraph.addText("d")
    paragraph.addElement(LineBreak())
    paragraph.addText("e")
    document.text.addElement(paragraph)
    stream = BytesIO()
    document.save(stream)
    data = stream.getvalue()
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        part_size = max(
            entry.file_size for entry in entries if entry.filename.endswith((".xml", ".rels"))
        )
        total_size = sum(entry.file_size for entry in entries)

    assert format_content(
        data,
        ".odt",
        ".md",
        resource_limits=ResourceLimits(
            max_decompressed_bytes=part_size, max_total_decompressed_bytes=total_size
        ),
    ) == "ab   c\td\ne\n"
    with pytest.raises(ResourceLimitError, match="max_decompressed_bytes"):
        format_content(
            data, ".odt", ".md", resource_limits=ResourceLimits(max_decompressed_bytes=part_size - 1)
        )
    with pytest.raises(ResourceLimitError, match="max_total_decompressed_bytes"):
        format_content(
            data, ".odt", ".md",
            resource_limits=ResourceLimits(max_total_decompressed_bytes=total_size - 1),
        )


def test_malformed_odt_content_xml_is_reported_with_format_context():
    from zipfile import ZipFile

    from odf.opendocument import OpenDocumentText

    source = BytesIO()
    OpenDocumentText().save(source)
    malformed = BytesIO()
    with ZipFile(source) as original, ZipFile(malformed, "w") as rewritten:
        for item in original.infolist():
            contents = original.read(item.filename)
            if item.filename == "content.xml":
                contents = b"<broken"
            rewritten.writestr(item, contents)

    with pytest.raises(DocumentParseError, match="Could not read ODT document"):
        format_content(malformed.getvalue(), ".odt", ".md")


@pytest.mark.parametrize(
    ("header", "encoding", "text"),
    [
        (b"\\ansi\\ansicpg1252 ", "cp1252", "café"),
        (b"\\ansi\\ansicpg1251 ", "cp1251", "Привет"),
        (b"\\ansi ", "cp1252", "café"),
    ],
)
def test_rtf_input_decodes_ansi_codepage(header: bytes, encoding: str, text: str):
    source = b"{\\rtf1" + header + text.encode(encoding) + b"}"

    assert format_content(source, ".rtf", ".md") == f"{text}\n"


def test_rtf_input_falls_back_for_unknown_ansi_codepage():
    source = b"{\\rtf1\\ansi\\ansicpg999999 text}"

    assert format_content(source, ".rtf", ".md") == "text\n"


@pytest.mark.parametrize(
    "source",
    [
        b"{\\rtf1\\ansi\\ansicpg999999 \\'e9}",
        b"{\\rtf1\\ansi\\ansicpg1251 {\\b\\ansicpg999999 \\'e9}}",
    ],
)
def test_rtf_unknown_codepage_hex_escapes_fall_back_to_windows_1252(source: bytes):
    assert format_content(source, ".rtf", ".md") == "é\n"


def test_rtf_fallback_does_not_rewrite_escaped_codepage_text():
    source = b"{\\rtf1 literal \\\\ansicpg1251 caf\xe9}"

    assert format_content(source, ".rtf", ".md") == r"literal \\ansicpg1251 café" + "\n"


def test_rtf_input_respects_max_input_bytes():
    source = b"{\\rtf1\\ansi text}"
    with pytest.raises(ResourceLimitError, match="max_input_bytes"):
        format_content(source, ".rtf", ".md", resource_limits=ResourceLimits(max_input_bytes=4))


def test_rtf_input_decodes_hex_escapes_in_group_using_declared_codepage():
    text = "\u041f\u0440\u0438\u0432\u0435\u0442"
    hex_bytes = b"".join(
        f"\\'{byte:02x}".encode("ascii") for byte in text.encode("cp1251")
    )
    source = b"{\\rtf1\\ansi\\ansicpg1251 {\\b " + hex_bytes + b"}\\par}"

    assert format_content(source, ".rtf", ".md") == f"{text}\n"


def test_rtf_nested_codepage_transition_current_python_behavior():
    source = br"{\rtf1\ansi\ansicpg1252 \'e9 {\ansicpg1251 \'cf} \'e9}"
    assert format_content(source, ".rtf", ".md") == "\u00e9 \u041f \u0439\n"


def test_hidden_unicode_is_reported_and_only_removed_when_requested(tmp_path: Path):
    source = tmp_path / "input.md"
    destination = tmp_path / "output.md"
    source.write_text("Visible \u2066hidden\u2069\u00a0👩\u200d💻", encoding="utf-8")

    findings = inspect_document(parse_markdown(source.read_text(encoding="utf-8")))
    assert [finding.codepoint for finding in findings] == ["U+2066", "U+2069", "U+00A0"]

    with pytest.warns(UserWarning, match="Text is preserved"):
        format_file(source, destination)
    assert "\u2066" in destination.read_text(encoding="utf-8")

    with pytest.warns(UserWarning, match="Text is preserved"):
        format_file(source, destination, remove_hidden_characters=True)
    assert destination.read_text(encoding="utf-8") == "Visible hidden 👩\u200d💻\n"


def test_suspicious_character_removal_preserves_emoji_joiners():
    document = parse_markdown("👩\u200d💻")

    cleaned = remove_suspicious_characters(document)

    assert cleaned.blocks[0].text == "👩\u200d💻"


def test_in_memory_formatting_warns_before_opt_in_cleanup():
    text = "a\u200bb 👩\u200d💻"

    with pytest.warns(UserWarning, match=r"U\+200B"):
        assert format_content(text, ".md", ".md") == text + "\n"
    with pytest.warns(UserWarning, match=r"U\+200B"):
        assert format_content(
            text, ".md", ".md", remove_hidden_characters=True
        ) == "ab 👩\u200d💻\n"


def test_resource_limits_reject_oversized_input_and_extracted_text():
    with pytest.raises(ResourceLimitError, match="max_input_bytes"):
        format_content(
            "# Resume",
            ".md",
            ".html",
            resource_limits=ResourceLimits(max_input_bytes=4),
        )

    assert "😀" in format_content(
        "😀",
        ".md",
        ".html",
        resource_limits=ResourceLimits(max_text_chars=1),
    )
    with pytest.raises(ResourceLimitError, match="max_text_chars"):
        format_content(
            "😀x",
            ".md",
            ".html",
            resource_limits=ResourceLimits(max_text_chars=1),
        )


def test_resource_limits_count_utf8_bytes_and_cover_file_inputs(tmp_path: Path):
    source = tmp_path / "input.md"
    destination = tmp_path / "output.md"
    source.write_bytes("é".encode())

    assert (
        format_content("é", ".md", ".md", resource_limits=ResourceLimits(max_input_bytes=2))
        == "é\n"
    )
    assert (
        format_content("é".encode(), ".md", ".md", resource_limits=ResourceLimits(max_input_bytes=2))
        == "é\n"
    )
    with pytest.raises(ResourceLimitError, match="max_input_bytes"):
        format_content("é", ".md", ".md", resource_limits=ResourceLimits(max_input_bytes=1))
    with pytest.raises(ResourceLimitError, match="max_input_bytes"):
        format_content("é".encode(), ".md", ".md", resource_limits=ResourceLimits(max_input_bytes=1))
    assert format_file(
        source, destination, resource_limits=ResourceLimits(max_input_bytes=2)
    ) == destination
    with pytest.raises(ResourceLimitError, match="max_input_bytes"):
        format_file(source, destination, resource_limits=ResourceLimits(max_input_bytes=1))


def test_file_byte_limit_does_not_determine_allocation_size(tmp_path: Path):
    source = tmp_path / "source.md"
    destination = tmp_path / "result.md"
    text = "x" * 65_535 + "\u00e9"
    source.write_bytes(text.encode("utf-8"))

    format_file(source, destination, resource_limits=ResourceLimits(max_input_bytes=sys.maxsize))
    assert destination.read_text(encoding="utf-8") == text + "\n"
    with pytest.raises(ResourceLimitError, match="max_input_bytes"):
        api_format_fix.inspect_file(source, ResourceLimits(max_input_bytes=65_536))


def test_input_limits_are_unlimited_when_omitted(tmp_path: Path):
    source = "é" * 32_768
    source_path = tmp_path / "input.md"
    destination = tmp_path / "output.md"
    source_path.write_text(source, encoding="utf-8")

    assert format_content(source, ".md", ".md") == f"{source}\n"
    assert format_file(source_path, destination) == destination


def test_extracted_text_limit_applies_to_docx_and_pdf():
    docx = format_content("Cat", ".md", ".docx")
    assert format_content(
        docx,
        ".docx",
        ".md",
        resource_limits=ResourceLimits(max_text_chars=3),
    ) == "Cat\n"

    with pytest.raises(ResourceLimitError, match="max_text_chars"):
        format_content(
            docx,
            ".docx",
            ".md",
            resource_limits=ResourceLimits(max_text_chars=2),
        )

    pdf = format_content("Cat", ".md", ".pdf")
    from pypdf import PdfReader

    extracted_text = PdfReader(BytesIO(pdf)).pages[0].extract_text() or ""
    exact_limit = len(extracted_text)
    assert "Cat" in format_content(
        pdf,
        ".pdf",
        ".md",
        resource_limits=ResourceLimits(max_text_chars=exact_limit),
    )
    with pytest.raises(ResourceLimitError, match="max_text_chars"):
        format_content(
            pdf,
            ".pdf",
            ".md",
            resource_limits=ResourceLimits(max_text_chars=exact_limit - 1),
        )


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_resource_limits_cap_decompressed_xml_parts(
    suffix: str, monkeypatch: pytest.MonkeyPatch
):
    from zipfile import ZipFile

    if suffix == ".docx":
        source = format_content("text", ".md", ".docx")
    else:
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        source_stream = BytesIO()
        document = OpenDocumentText()
        paragraph = P()
        paragraph.addText("text")
        document.text.addElement(paragraph)
        document.save(source_stream)
        source = source_stream.getvalue()

    rewritten = BytesIO()
    with ZipFile(BytesIO(source)) as archive, ZipFile(rewritten, "w") as output:
        xml_parts = {
            info.filename: archive.read(info.filename)
            for info in archive.infolist()
            if info.filename.lower().endswith((".xml", ".rels"))
        }
        part_name = max(xml_parts, key=lambda name: len(xml_parts[name]))
        limit = len(xml_parts[part_name])
        assert sum(map(len, xml_parts.values())) > limit
        for info in archive.infolist():
            contents = archive.read(info.filename)
            if info.filename == part_name:
                contents += b" " * 16
            output.writestr(info, contents)

    from api_format_fix import renderer

    original_zip_file = renderer.ZipFile

    class NoOversizedPartInflation(original_zip_file):
        def open(self, name, mode="r", pwd=None, *, force_zip64=False):
            name = name.filename if hasattr(name, "filename") else name
            if name == part_name:
                raise AssertionError("oversized part was inflated before its size check")
            return super().open(name, mode, pwd, force_zip64=force_zip64)

    assert format_content(
        source, suffix, ".md", resource_limits=ResourceLimits(max_decompressed_bytes=limit)
    )
    monkeypatch.setattr(renderer, "ZipFile", NoOversizedPartInflation)
    with pytest.raises(ResourceLimitError, match="max_decompressed_bytes"):
        format_content(
            rewritten.getvalue(),
            suffix,
            ".md",
            resource_limits=ResourceLimits(max_decompressed_bytes=limit),
        )


@pytest.mark.parametrize("part_name", ["word/styles.xml", "word/numbering.xml"])
def test_docx_parts_independently_honor_decompressed_byte_boundary(part_name: str):
    from zipfile import ZIP_STORED, ZipFile

    source = format_content("text", ".md", ".docx")
    rewritten = BytesIO()
    with ZipFile(BytesIO(source)) as archive, ZipFile(rewritten, "w") as output:
        parts = {info.filename: archive.read(info) for info in archive.infolist()}
        size = max(len(contents) for contents in parts.values()) + 8
        parts[part_name] += b" " * (size - len(parts[part_name]))
        for name, contents in parts.items():
            output.writestr(name, contents, compress_type=ZIP_STORED)

    for limit in (size + 1, size):
        assert format_content(
            rewritten.getvalue(),
            ".docx",
            ".md",
            resource_limits=ResourceLimits(max_decompressed_bytes=limit),
        ) == "text\n"
    with pytest.raises(ResourceLimitError, match=rf"{part_name}.*max_decompressed_bytes"):
        format_content(
            rewritten.getvalue(),
            ".docx",
            ".md",
            resource_limits=ResourceLimits(max_decompressed_bytes=size - 1),
        )


@pytest.mark.parametrize(
    ("suffix", "part"),
    [
        (".docx", "word/document.xml"),
        (".docx", "word/styles.xml"),
        (".docx", "word/numbering.xml"),
        (".odt", "content.xml"),
    ],
)
@pytest.mark.parametrize("broken_xml", [b"<broken", b"<root><child>"])
def test_malformed_and_truncated_package_xml_reports_format_error(
    suffix: str, part: str, broken_xml: bytes
):
    from zipfile import ZipFile

    if suffix == ".docx":
        source = BytesIO(format_content("text", ".md", ".docx"))
    else:
        from odf.opendocument import OpenDocumentText

        source = BytesIO()
        OpenDocumentText().save(source)

    malformed = BytesIO()
    with ZipFile(source) as original, ZipFile(malformed, "w") as rewritten:
        assert part in original.namelist()
        for info in original.infolist():
            contents = broken_xml if info.filename == part else original.read(info)
            rewritten.writestr(info, contents)
    with pytest.raises(DocumentParseError, match=f"Could not read {suffix[1:].upper()} document"):
        format_content(malformed.getvalue(), suffix, ".md")


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_duplicate_document_entries_currently_use_last_entry(suffix: str):
    from zipfile import ZipFile

    if suffix == ".docx":
        stream = BytesIO(format_content("first", ".md", ".docx"))
        part = "word/document.xml"
    else:
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        document = OpenDocumentText()
        paragraph = P()
        paragraph.addText("first")
        document.text.addElement(paragraph)
        stream = BytesIO()
        document.save(stream)
        part = "content.xml"

    with ZipFile(stream, "a") as archive:
        original = archive.read(part)
        replacement = original.replace(b">first<", b">second<")
        assert replacement != original
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr(part, replacement)

    assert format_content(stream.getvalue(), suffix, ".md") == "second\n"


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_malformed_zip_directory_metadata_current_python_behavior(suffix: str):
    from zipfile import ZIP_DEFLATED, ZipFile

    if suffix == ".docx":
        source = format_content("text", ".md", ".docx")
    else:
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        document = OpenDocumentText()
        paragraph = P()
        paragraph.addText("text")
        document.text.addElement(paragraph)
        stream = BytesIO()
        document.save(stream)
        source = stream.getvalue()

    end = source.rfind(b"PK\x05\x06")
    assert end >= 0
    directory = end - int.from_bytes(source[end + 12 : end + 16], "little")
    assert source[directory : directory + 4] == b"PK\x01\x02"

    disk_count = bytearray(source)
    disk_count[end + 8 : end + 10] = b"\0\0"
    assert format_content(bytes(disk_count), suffix, ".md") == "text\n"

    signature = bytearray(source)
    signature[directory : directory + 4] = b"\0" * 4
    with pytest.raises(DocumentParseError, match="central directory"):
        format_content(bytes(signature), suffix, ".md")

    offset = bytearray(source)
    offset[end + 16 : end + 20] = (directory + 1).to_bytes(4, "little")
    with pytest.raises(DocumentParseError, match=f"Could not read {suffix[1:].upper()} document"):
        format_content(bytes(offset), suffix, ".md")

    with pytest.raises(DocumentParseError):
        format_content(source[:end], suffix, ".md")

    part = "word/document.xml" if suffix == ".docx" else "content.xml"
    with ZipFile(BytesIO(source)) as archive:
        info = archive.getinfo(part)
        assert info.compress_type == ZIP_DEFLATED
        assert info.compress_size > 1
        assert not info.flag_bits & 0x08
        local = info.header_offset
        data_start = (
            local + 30
            + int.from_bytes(source[local + 26 : local + 28], "little")
            + int.from_bytes(source[local + 28 : local + 30], "little")
        )
        remaining_size = info.compress_size // 2
        removed = data_start + remaining_size
        removed_size = info.compress_size - remaining_size
    truncated = bytearray(source[:removed] + source[removed + removed_size :])
    truncated[local + 18 : local + 22] = remaining_size.to_bytes(4, "little")
    cursor = directory - removed_size
    new_end = end - removed_size
    while cursor < new_end:
        assert truncated[cursor : cursor + 4] == b"PK\x01\x02"
        local_offset = int.from_bytes(truncated[cursor + 42 : cursor + 46], "little")
        if local_offset == local:
            truncated[cursor + 20 : cursor + 24] = remaining_size.to_bytes(4, "little")
        if local_offset > removed:
            truncated[cursor + 42 : cursor + 46] = (
                local_offset - removed_size
            ).to_bytes(4, "little")
        cursor += (
            46
            + int.from_bytes(truncated[cursor + 28 : cursor + 30], "little")
            + int.from_bytes(truncated[cursor + 30 : cursor + 32], "little")
            + int.from_bytes(truncated[cursor + 32 : cursor + 34], "little")
        )
    assert cursor == new_end
    truncated[new_end + 16 : new_end + 20] = (directory - removed_size).to_bytes(4, "little")
    with ZipFile(BytesIO(truncated)) as archive:
        assert archive.getinfo(part).compress_size == remaining_size
    with pytest.raises(DocumentParseError):
        format_content(bytes(truncated), suffix, ".md")


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_xml_nesting_limit_applies_to_docx_and_odt(suffix: str):
    from zipfile import ZipFile

    corpus = _hostile_inputs()
    limit = int(corpus["maxXmlNestingDepth"])
    over_limit = int(corpus["xmlNestingDepth"])
    if suffix == ".docx":
        source = format_content("text", ".md", ".docx")
        part_name = "word/document.xml"
        wrapper = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body>"
        )
        closing = "</w:body></w:document>"
        wrapper_depth = 2
        nested_tag = "w:customXml"
    else:
        from odf.opendocument import OpenDocumentText

        source_stream = BytesIO()
        OpenDocumentText().save(source_stream)
        source = source_stream.getvalue()
        part_name = "content.xml"
        wrapper = (
            '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
            'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
            "<office:body><office:text><text:p>"
        )
        closing = "</text:p></office:text></office:body></office:document-content>"
        wrapper_depth = 4
        nested_tag = "text:span"

    def package_with_depth(depth: int) -> bytes:
        nested = f"<{nested_tag}>" * depth + "x" + f"</{nested_tag}>" * depth
        rewritten = BytesIO()
        with ZipFile(BytesIO(source)) as archive, ZipFile(rewritten, "w") as output:
            for info in archive.infolist():
                contents = (
                    (wrapper + nested + closing).encode("utf-8")
                    if info.filename == part_name
                    else archive.read(info.filename)
                )
                output.writestr(info, contents)
        return rewritten.getvalue()

    for depth in (limit - 1, limit):
        format_content(package_with_depth(depth - wrapper_depth), suffix, ".md")
    started = time.perf_counter()
    with pytest.raises(DocumentParseError, match=f"deeper than {limit} levels"):
        format_content(
            package_with_depth(over_limit - wrapper_depth), suffix, ".md"
        )
    elapsed = time.perf_counter() - started
    assert elapsed < 1, f"{suffix} XML depth check took {elapsed:.3f}s"


@pytest.mark.parametrize(
    ("part", "closing"),
    [("word/styles.xml", b"</w:styles>"), ("word/numbering.xml", b"</w:numbering>")],
)
def test_docx_auxiliary_xml_depth_boundaries(part: str, closing: bytes):
    from zipfile import ZipFile

    source = format_content("text", ".md", ".docx")
    limit = int(_hostile_inputs()["maxXmlNestingDepth"])

    def package_with_depth(depth: int) -> bytes:
        nested = b"<w:x>" * (depth - 1) + b"</w:x>" * (depth - 1)
        result = BytesIO()
        with ZipFile(BytesIO(source)) as original, ZipFile(result, "w") as rewritten:
            for entry in original.infolist():
                contents = original.read(entry)
                if entry.filename == part:
                    assert closing in contents
                    contents = contents.replace(closing, nested + closing)
                rewritten.writestr(entry.filename, contents)
        return result.getvalue()

    for depth in (limit - 1, limit):
        assert format_content(package_with_depth(depth), ".docx", ".md") == "text\n"
    with pytest.raises(DocumentParseError, match=f"deeper than {limit} levels"):
        format_content(package_with_depth(limit + 1), ".docx", ".md")


def test_resource_limits_validate_with_shared_names_and_messages():
    for field in _cross_platform_contract()["resourceLimits"]:
        ResourceLimits(**{field["pythonName"]: 1})
        with pytest.raises(
            InvalidOptionError,
            match=field["pythonName"],
        ) as error:
            ResourceLimits(**{field["pythonName"]: 0})
        assert "must be a positive integer when set." in str(error.value)

    with pytest.raises(InvalidOptionError, match="max_decompressed_bytes"):
        ResourceLimits(max_decompressed_bytes=True)


def test_zip_compression_ratio_is_rejected_from_shared_fixture():
    from zipfile import ZIP_DEFLATED, ZipFile

    source = format_content("text", ".md", ".docx")
    expanded = BytesIO()
    payload = "A" * int(_hostile_inputs()["compressionPayloadRepeat"])
    with ZipFile(BytesIO(source)) as archive, ZipFile(
        expanded, "w", compression=ZIP_DEFLATED
    ) as output:
        for info in archive.infolist():
            output.writestr(info, archive.read(info.filename))
        output.writestr("custom/payload.bin", payload)

    with ZipFile(BytesIO(expanded.getvalue())) as archive:
        payload_info = archive.getinfo("custom/payload.bin")
        ratio = payload_info.file_size / payload_info.compress_size
    assert ratio > int(_hostile_inputs()["maxZipCompressionRatio"])

    started = time.perf_counter()
    with pytest.raises(ResourceLimitError, match="maximum ZIP compression ratio"):
        format_content(expanded.getvalue(), ".docx", ".md")
    elapsed = time.perf_counter() - started
    assert elapsed < 1, f"ZIP ratio check took {elapsed:.3f}s"


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_zip_compression_ratio_boundary(suffix: str):
    from zipfile import ZIP_DEFLATED, ZipFile

    if suffix == ".docx":
        source = format_content("text", ".md", ".docx")
    else:
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        document = OpenDocumentText()
        paragraph = P()
        paragraph.addText("text")
        document.text.addElement(paragraph)
        stream = BytesIO()
        document.save(stream)
        source = stream.getvalue()

    corpus = _hostile_inputs()
    exact_size = int(corpus["zipRatioBoundaryPayloadSize"])
    compressed_size = int(corpus["zipRatioBoundaryCompressedBytes"])
    ratio = int(corpus["maxZipCompressionRatio"])
    assert exact_size == compressed_size * ratio
    for payload_size in (exact_size - 1, exact_size, exact_size + 1):
        stream = BytesIO()
        with ZipFile(BytesIO(source)) as original, ZipFile(stream, "w") as archive:
            for entry in original.infolist():
                archive.writestr(entry, original.read(entry))
            archive.writestr(
                "custom/payload.bin", b"A" * payload_size,
                compress_type=ZIP_DEFLATED, compresslevel=6,
            )
        with ZipFile(stream) as archive:
            assert archive.getinfo("custom/payload.bin").compress_size == compressed_size
        if payload_size <= exact_size:
            assert format_content(stream.getvalue(), suffix, ".md") == "text\n"
        else:
            with pytest.raises(ResourceLimitError, match="maximum ZIP compression ratio"):
                format_content(stream.getvalue(), suffix, ".md")


def test_html_nesting_cap_matches_shared_cross_platform_fixture():
    corpus = _hostile_inputs()
    depth_limit = int(corpus["maxHtmlNestingDepth"])
    over_limit = int(corpus["htmlNestingDepth"])

    for depth in (depth_limit - 1, depth_limit):
        assert format_content("<x>" * depth + "ok" + "</x>" * depth, ".html", ".md") == "ok\n"
    assert format_content("<br>" * over_limit + "ok", ".html", ".md")
    with pytest.raises(DocumentParseError, match=f"deeper than {depth_limit} levels"):
        format_content("<x>" * over_limit + "text" + "</x>" * over_limit, ".html", ".md")


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("<div><span>one</div>tail", "one tail\n"),
        ("<p>one<b>two</p>three</b>", "onetwo three\n"),
        ("<div><script>hidden</div>tail", ""),
    ],
)
def test_malformed_html_nesting_preserves_current_extraction(source: str, expected: str):
    assert format_content(source, ".html", ".md") == expected


def test_rtf_group_and_control_word_limits_use_shared_fixture():
    corpus = _hostile_inputs()
    group_depth = int(corpus["rtfGroupDepth"])
    control_word = str(corpus["overlongRtfControlWord"])
    nested = b"{\\rtf1" + b"{" * (group_depth - 1) + b"text" + b"}" * group_depth
    overlong = b"{\\rtf1\\" + control_word.encode("ascii") + b" text}"

    with pytest.raises(ResourceLimitError, match="group nesting"):
        format_content(nested, ".rtf", ".md")
    with pytest.raises(ResourceLimitError, match="control word"):
        format_content(overlong, ".rtf", ".md")


def test_html_and_rtf_readers_handle_deterministic_fuzz_inputs():
    generator = random.Random(1305)
    text_alphabet = "abc XYZ 012<> &"
    tags = ("div", "span", "p", "strong", "script")
    for _ in range(100):
        text = "".join(generator.choice(text_alphabet) for _ in range(generator.randrange(1, 80)))
        tag = generator.choice(tags)
        html_input = f'<{tag} data-x="{generator.randrange(100)}">{text}</{tag}>'
        assert isinstance(format_content(html_input, ".html", ".md"), str)

        rtf_group = "{\\b " + text.replace("{", r"\\{").replace("}", r"\\}") + "}"
        rtf_input = f"{{\\rtf1 {rtf_group}\\par}}"
        assert isinstance(format_content(rtf_input.encode("ascii"), ".rtf", ".md"), str)


def test_bounded_parsers_keep_adversarial_inputs_within_time_budget():
    corpus = _hostile_inputs()
    depth = int(corpus["maxHtmlNestingDepth"])
    html_input = "<x>" * depth + "ok" + "</x>" * depth
    rtf_input = b"{\\rtf1 " + b"a " * 100_000 + b"}"
    started = time.perf_counter()
    format_content(html_input, ".html", ".md")
    format_content(rtf_input, ".rtf", ".md")
    elapsed = time.perf_counter() - started
    assert elapsed < 5, f"bounded HTML and RTF parsers took {elapsed:.3f}s"


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_total_decompressed_limit_counts_all_zip_entries(suffix: str):
    from zipfile import ZipFile

    if suffix == ".docx":
        source = format_content("text", ".md", ".docx")
    else:
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        source_stream = BytesIO()
        document = OpenDocumentText()
        paragraph = P()
        paragraph.addText("text")
        document.text.addElement(paragraph)
        document.save(source_stream)
        source = source_stream.getvalue()

    expanded = BytesIO()
    with ZipFile(BytesIO(source)) as archive, ZipFile(expanded, "w") as output:
        for info in archive.infolist():
            output.writestr(info, archive.read(info.filename))
        output.writestr("custom/attachment.bin", b"a" * 1024)

    with ZipFile(BytesIO(expanded.getvalue())) as archive:
        total_size = sum(info.file_size for info in archive.infolist())

    for limit in (total_size + 1, total_size):
        assert "text" in format_content(
            expanded.getvalue(),
            suffix,
            ".md",
            resource_limits=ResourceLimits(max_total_decompressed_bytes=limit),
        )
    with pytest.raises(ResourceLimitError, match="max_total_decompressed_bytes"):
        format_content(
            expanded.getvalue(),
            suffix,
            ".md",
            resource_limits=ResourceLimits(max_total_decompressed_bytes=total_size - 1),
        )


@pytest.mark.parametrize("suffix", [".docx", ".odt"])
def test_zip_entry_count_and_central_directory_limits_apply(suffix: str):
    from zipfile import ZipFile

    if suffix == ".docx":
        source = format_content("bounded", ".md", ".docx")
    else:
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        source_stream = BytesIO()
        document = OpenDocumentText()
        paragraph = P()
        paragraph.addText("bounded")
        document.text.addElement(paragraph)
        document.save(source_stream)
        source = source_stream.getvalue()

    def archive_with_entry_count(entry_count: int) -> bytes:
        result = BytesIO()
        with ZipFile(BytesIO(source)) as original, ZipFile(result, "w") as archive:
            for info in original.infolist():
                archive.writestr(info, original.read(info.filename))
            for index in range(entry_count - len(original.infolist())):
                archive.writestr(f"custom/{index}.bin", b"")
        return result.getvalue()

    for count in (9_999, 10_000):
        assert "bounded" in format_content(
            archive_with_entry_count(count), suffix, ".md"
        )
    oversized_count = bytearray(archive_with_entry_count(10_001))
    with pytest.raises(ResourceLimitError, match="maximum entry count"):
        format_content(bytes(oversized_count), suffix, ".md")
    oversized_count[-14:-10] = b"\x01\x00\x01\x00"
    with pytest.raises(ResourceLimitError, match="maximum entry count"):
        format_content(bytes(oversized_count), suffix, ".md")

    oversized_directory = bytearray(source)
    end_record = oversized_directory.rfind(b"PK\x05\x06")
    assert end_record >= 0
    oversized_directory[end_record + 12 : end_record + 16] = (
        16 * 1024 * 1024 + 1
    ).to_bytes(4, "little")
    with pytest.raises(ResourceLimitError, match="central directory exceeds maximum size"):
        format_content(bytes(oversized_directory), suffix, ".md")


def test_zip_central_directory_size_boundaries():
    from zipfile import ZipFile, ZipInfo

    source = format_content("bounded", ".md", ".docx")
    limit = 16 * 1024 * 1024
    for size in (limit - 1, limit, limit + 1):
        result = BytesIO()
        remaining = size - int.from_bytes(source[-10:-6], "little")
        with ZipFile(BytesIO(source)) as original, ZipFile(result, "w") as archive:
            for info in original.infolist():
                archive.writestr(info, original.read(info.filename))
            for index in range((remaining + 65_535) // 65_536):
                info = ZipInfo(f"custom/{index:04}.bin")
                record_size = min(65_536, remaining)
                info.comment = b"x" * (record_size - 46 - len(info.filename))
                archive.writestr(info, b"")
                remaining -= record_size

        data = result.getvalue()
        assert int.from_bytes(data[-10:-6], "little") == size
        if size <= limit:
            assert format_content(data, ".docx", ".md") == "bounded\n"
        else:
            with pytest.raises(ResourceLimitError, match="central directory exceeds maximum size"):
                format_content(data, ".docx", ".md")


def test_resource_limits_reject_pdf_page_count():
    one_page_pdf = format_content("Single page", ".md", ".pdf")
    assert "Single page" in format_content(
        one_page_pdf,
        ".pdf",
        ".md",
        resource_limits=ResourceLimits(max_pdf_pages=1),
    )

    pdf = format_content(
        "\n\n".join(f"Paragraph {index}" for index in range(120)),
        ".md",
        ".pdf",
    )

    with pytest.raises(ResourceLimitError, match="max_pdf_pages"):
        format_content(
            pdf,
            ".pdf",
            ".md",
            resource_limits=ResourceLimits(max_pdf_pages=1),
        )


def test_encrypted_pdf_is_rejected_with_format_context():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("secret")
    encrypted_pdf = BytesIO()
    writer.write(encrypted_pdf)

    with pytest.raises(DocumentParseError, match="encrypted PDFs are not supported"):
        format_content(encrypted_pdf.getvalue(), ".pdf", ".md")


def test_scanned_pdf_without_text_layer_returns_empty_text():
    from reportlab.pdfgen.canvas import Canvas

    output = BytesIO()
    pdf = Canvas(output)
    pdf.showPage()
    pdf.save()

    assert format_content(output.getvalue(), ".pdf", ".md") == ""


def test_pdf_output_does_not_preserve_unsupported_unicode_with_builtin_fonts():
    from pypdf import PdfReader

    pdf = format_content("ASCII café € — “quoted” Привет 😀", ".md", ".pdf")
    extracted = PdfReader(BytesIO(pdf)).pages[0].extract_text()

    assert extracted.startswith("ASCII café € — “quoted” ")
    assert "Привет" not in extracted
    assert "😀" not in extracted


def test_malformed_pdf_error_includes_source_path(tmp_path: Path):
    source = tmp_path / "broken.pdf"
    source.write_bytes(b"not a PDF")

    with pytest.raises(DocumentParseError, match="broken.pdf"):
        format_file(source, tmp_path / "output.md")


def test_truncated_pdf_has_a_concise_error():
    with pytest.raises(DocumentParseError, match="missing %%EOF marker"):
        format_content(b"%PDF-1.7\n", ".pdf", ".md")


def test_malformed_docx_xml_has_a_concise_format_error():
    from zipfile import ZipFile

    from docx import Document as WordDocument

    original = BytesIO()
    WordDocument().save(original)
    malformed = BytesIO()
    with ZipFile(original) as source, ZipFile(malformed, "w") as destination:
        for item in source.infolist():
            contents = source.read(item.filename)
            if item.filename == "word/document.xml":
                contents = b"<broken"
            destination.writestr(item, contents)

    with pytest.raises(DocumentParseError, match="Could not read DOCX document"):
        format_content(malformed.getvalue(), ".docx", ".md")


def test_truncated_docx_archive_has_a_concise_format_error():
    from docx import Document as WordDocument

    source = BytesIO()
    document = WordDocument()
    document.add_paragraph("Document text")
    document.save(source)

    with pytest.raises(DocumentParseError, match="Could not read DOCX document"):
        format_content(source.getvalue()[:-22], ".docx", ".md")


def test_docx_split_runs_preserve_unicode_and_escape_html():
    from docx import Document as WordDocument

    source = BytesIO()
    document = WordDocument()
    paragraph = document.add_paragraph()
    paragraph.add_run("caf\u00e9 ")
    paragraph.add_run("<script>alert(1)</script>")
    document.save(source)

    rendered = format_content(source.getvalue(), ".docx", ".html")

    assert "<p>caf\u00e9 &lt;script&gt;alert(1)&lt;/script&gt;</p>" in rendered
    assert "<script>" not in rendered


def test_docx_and_pdf_outputs_keep_hostile_markup_literal():
    from zipfile import ZipFile

    from pypdf import PdfReader

    text = '<script>alert(1)</script> & "quoted" \'apostrophe\' café'
    docx = format_content(text, ".md", ".docx")
    with ZipFile(BytesIO(docx)) as archive:
        document_xml = archive.read("word/document.xml").decode("utf-8")

    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in document_xml
    assert "&amp;" in document_xml
    assert "<script>" not in document_xml
    assert format_content(docx, ".docx", ".md") == (
        r"\<script\>alert\(1\)\<\/script\> \& \"quoted\" \'apostrophe\' café" + "\n"
    )

    pdf = format_content(text, ".md", ".pdf")
    extracted = PdfReader(BytesIO(pdf)).pages[0].extract_text() or ""
    assert '<script>alert(1)</script> & "quoted" \'apostrophe\' café' in extracted


def test_docx_without_optional_numbering_preserves_body_text():
    from docx import Document as WordDocument
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    document = WordDocument()
    document.add_paragraph("Budget notes")
    numbering = next(rel for rel in document.part.rels.values() if rel.reltype == RT.NUMBERING)
    document.part.drop_rel(numbering.rId)
    source = BytesIO()
    document.save(source)

    assert format_content(source.getvalue(), "docx", "md") == "Budget notes\n"


def test_docx_without_required_package_metadata_reports_parse_error():
    source = BytesIO()
    with ZipFile(source, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")

    with pytest.raises(DocumentParseError, match="Could not read DOCX document") as error:
        format_content(source.getvalue(), "docx", "md")
    assert isinstance(error.value.__cause__, KeyError)


def test_docx_numbering_preserves_order_bullets_and_restarts():
    from zipfile import ZipFile

    from docx import Document as WordDocument

    source_document = WordDocument()
    for text, number_id in (
        ("First", 7),
        ("Second", 7),
        ("Bullet", 8),
        ("Restarted", 9),
        ("Started at four", 10),
    ):
        paragraph = source_document.add_paragraph()
        paragraph.add_run(text)
        numbering = paragraph._p.get_or_add_pPr().get_or_add_numPr()
        numbering.get_or_add_ilvl().val = 0
        numbering.get_or_add_numId().val = number_id
    source = BytesIO()
    source_document.save(source)

    numbering_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>
  <w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>
  <w:num w:numId="7"><w:abstractNumId w:val="0"/></w:num>
  <w:num w:numId="8"><w:abstractNumId w:val="1"/></w:num>
  <w:num w:numId="9"><w:abstractNumId w:val="0"/></w:num>
  <w:num w:numId="10"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="4"/>
    <w:lvl w:ilvl="0"><w:start w:val="2"/><w:numFmt w:val="decimal"/></w:lvl>
  </w:lvlOverride></w:num>
</w:numbering>"""
    numbered_source = BytesIO()
    with ZipFile(source) as source_archive, ZipFile(numbered_source, "w") as target_archive:
        for item in source_archive.infolist():
            contents = (
                numbering_xml
                if item.filename == "word/numbering.xml"
                else source_archive.read(item.filename)
            )
            target_archive.writestr(item, contents)

    data = numbered_source.getvalue()
    markdown = format_content(data, ".docx", ".md")
    assert markdown == (
        "1. First\n2. Second\n\n- Bullet\n\n1. Restarted\n\n4. Started at four\n"
    )
    assert format_content(data, ".docx", ".md", remove_hidden_characters=True) == markdown
    html = format_content(data, ".docx", ".html")
    assert "<ol>\n<li>First</li>\n<li>Second</li>\n</ol>" in html
    assert "<ul>\n<li>Bullet</li>\n</ul>" in html
    assert "<ol>\n<li>Restarted</li>\n</ol>" in html
    assert '<ol start="4">\n<li>Started at four</li>\n</ol>' in html

    rendered_docx = format_content(data, ".docx", ".docx")
    assert format_content(rendered_docx, ".docx", ".md") == markdown
    from pypdf import PdfReader

    pdf = format_content(data, ".docx", ".pdf")
    pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages)
    assert "1. Restarted" in pdf_text
    assert "4. Started at four" in pdf_text


def test_docx_preserves_tabs_and_breaks_and_omits_deleted_text():
    from zipfile import ZipFile

    from docx import Document as WordDocument

    original = BytesIO()
    WordDocument().save(original)
    source = BytesIO()
    case = _cross_platform_contract()["docxWhitespace"]
    fixture_path = Path(__file__).resolve().parents[2] / "test-fixtures" / case["xml"]
    document_xml = fixture_path.read_bytes()
    with ZipFile(original) as archive, ZipFile(source, "w") as rewritten:
        for item in archive.infolist():
            contents = archive.read(item.filename)
            if item.filename == "word/document.xml":
                contents = document_xml
            rewritten.writestr(item, contents)

    rendered = format_content(source.getvalue(), ".docx", ".md")

    assert rendered == case["expected"]


def test_malformed_odt_is_reported_with_format_context():
    with pytest.raises(DocumentParseError, match="Could not read ODT document"):
        format_content(b"not an ODT archive", ".odt", ".md")


def test_cv_input_can_be_styled_as_html(tmp_path: Path):
    source = tmp_path / "resume.cv"
    destination = tmp_path / "resume.html"
    source.write_text("# Experience\n\n- Built useful tools", encoding="utf-8")

    format_file(source, destination, preset="friendly", color_scheme="navy")

    rendered = destination.read_text(encoding="utf-8")
    assert "<h1>Experience</h1>" in rendered
    assert "<li>Built useful tools</li>" in rendered
    assert "#17365d" in rendered


def test_format_file_accepts_paths_outside_the_working_directory(tmp_path: Path):
    source = tmp_path / "input.md"
    destination = tmp_path / "output.html"
    source.write_text("# Summary", encoding="utf-8")

    result = format_file(source, destination)

    assert result == destination
    assert "<h1>Summary</h1>" in destination.read_text(encoding="utf-8")


def test_custom_template_and_palette_are_supported(tmp_path: Path):
    source = tmp_path / "input.md"
    destination = tmp_path / "output.html"
    source.write_text("A document.", encoding="utf-8")
    template = Template("custom", "Georgia", 12, 18, "custom")
    colors = ColorScheme("custom", "#111111", "#222222", "#333333")

    format_file(source, destination, preset=template, color_scheme=colors)

    rendered = destination.read_text(encoding="utf-8")
    assert "Georgia" in rendered
    assert "#222222" in rendered


def test_unknown_preset_fails_explicitly(tmp_path: Path):
    source = tmp_path / "input.md"
    source.write_text("A document.", encoding="utf-8")

    with pytest.raises(InvalidOptionError, match="Unknown preset"):
        format_file(source, tmp_path / "output.html", preset="unlisted")


def test_custom_template_rejects_unsafe_css_values(tmp_path: Path):
    source = tmp_path / "input.md"
    source.write_text("A document.", encoding="utf-8")
    unsafe_colors = ColorScheme("unsafe", "#111111", "</style><script>", "#333333")

    with pytest.raises(InvalidOptionError, match="six-digit hexadecimal"):
        format_file(source, tmp_path / "output.html", color_scheme=unsafe_colors)


@pytest.mark.parametrize("suffix", [".pdf", "docx"])
def test_text_renderer_rejects_binary_outputs_with_typed_guidance(suffix: str):
    with pytest.raises(UnsupportedFormatError, match="format_content.*format_file"):
        api_format_fix.render_document(parse_markdown("Body"), suffix)


def test_unsupported_output_fails_explicitly(tmp_path: Path):
    source = tmp_path / "input.md"
    source.write_text("A document.", encoding="utf-8")

    with pytest.raises(UnsupportedFormatError, match="Unsupported output format"):
        format_file(source, tmp_path / "output.doc", preset="formal")


def test_unsupported_formats_fail_explicitly_for_in_memory_and_files(tmp_path: Path):
    with pytest.raises(UnsupportedFormatError, match="Unsupported input format '.xyz'"):
        format_content("document", ".xyz", ".md")
    with pytest.raises(UnsupportedFormatError, match=r"Unsupported input format '\(no extension\)'"):
        format_content("document", "", ".md")
    with pytest.raises(UnsupportedFormatError, match="Unsupported output format '.xyz'"):
        format_content("document", ".md", ".xyz")
    with pytest.raises(UnsupportedFormatError, match=r"Unsupported output format '\(no extension\)'"):
        format_content("document", ".md", "")

    with pytest.raises(UnsupportedFormatError, match="Unsupported input format '.xyz'"):
        format_file(tmp_path / "missing.xyz", tmp_path / "output.md")
    with pytest.raises(UnsupportedFormatError, match=r"Unsupported input format '\(no extension\)'"):
        format_file(tmp_path / "missing", tmp_path / "output.md")
    with pytest.raises(UnsupportedFormatError, match=r"Unsupported output format '\(no extension\)'"):
        format_file(tmp_path / "missing.xyz", tmp_path / "output")


def test_docx_and_pdf_outputs_are_created(tmp_path: Path):
    source = tmp_path / "input.md"
    source.write_text("# Summary\n\n- First item", encoding="utf-8")
    docx_path = tmp_path / "output.docx"
    pdf_path = tmp_path / "output.pdf"

    format_file(source, docx_path)
    format_file(source, pdf_path)

    assert docx_path.read_bytes().startswith(b"PK")
    assert pdf_path.read_bytes().startswith(b"%PDF")

    docx_html = tmp_path / "docx.html"
    pdf_html = tmp_path / "pdf.html"
    format_file(docx_path, docx_html)
    format_file(pdf_path, pdf_html)
    assert "Summary" in docx_html.read_text(encoding="utf-8")
    assert "First item" in docx_html.read_text(encoding="utf-8")
    pdf_text = pdf_html.read_text(encoding="utf-8")
    assert "Summary" in pdf_text
    assert "\u2022 First item" in pdf_text


def test_in_memory_api_round_trips_docx_and_pdf_bytes():
    html = format_content("# Summary", "md", "html")
    assert isinstance(html, str)
    assert "<h1>Summary</h1>" in html

    source = b"# Summary\n\n- First item"

    docx_data = format_content(source, "md", ".docx")
    assert isinstance(docx_data, bytes)
    docx_html = format_content(docx_data, "docx", "html")
    assert isinstance(docx_html, str)
    assert "<h1>Summary</h1>" in docx_html
    assert "<li>First item</li>" in docx_html

    pdf_data = format_content(source, ".md", "pdf")
    assert isinstance(pdf_data, bytes)
    pdf_markdown = format_content(pdf_data, ".pdf", "md")
    assert isinstance(pdf_markdown, str)
    assert "Summary" in pdf_markdown
    assert "\u2022 First item" in pdf_markdown


def test_core_formats_work_without_optional_dependencies():
    script = textwrap.dedent(
        """
        import builtins

        optional_modules = {"docx", "odf", "pypdf", "reportlab", "striprtf"}
        original_import = builtins.__import__

        def import_without_optional_dependency(name, *args, **kwargs):
            if name.split(".", 1)[0] in optional_modules:
                raise ModuleNotFoundError(f"No module named {name!r}")
            return original_import(name, *args, **kwargs)

        builtins.__import__ = import_without_optional_dependency

        from api_format_fix import format_content

        html = format_content("# Resume", ".md", ".html")
        markdown = format_content(html, ".html", ".md")
        assert "<h1>Resume</h1>" in html
        assert "Resume" in markdown
        """
    )
    package_root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(package_root / "src")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=package_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("input_data", ["café", "café".encode()])
def test_text_api_accepts_unicode_strings_and_utf8_bytes(input_data: str | bytes):
    assert format_content(input_data, ".md", ".md") == "café\n"


@pytest.mark.parametrize("input_data", [bytearray(b"text"), memoryview(b"text")])
def test_text_api_rejects_unsupported_input_types(input_data: bytearray | memoryview):
    with pytest.raises(TypeError, match="input_data must be str or bytes"):
        format_content(input_data, ".md", ".md")

    with pytest.raises(TypeError, match="Input for .docx must be bytes"):
        format_content("text", ".docx", ".md")


@pytest.mark.parametrize("input_data", [b"caf\xff", b"caf\xe2\x82"])
def test_invalid_utf8_reports_byte_offset_for_memory_and_files(
    input_data: bytes, tmp_path: Path
):
    with pytest.raises(DocumentParseError, match="MD document as UTF-8 at byte offset 3"):
        format_content(input_data, ".md", ".html")

    source = tmp_path / "input.md"
    destination = tmp_path / "output.html"
    source.write_bytes(input_data)
    with pytest.raises(DocumentParseError, match="MD document as UTF-8 at byte offset 3"):
        format_file(source, destination)
    assert not destination.exists()


@pytest.mark.parametrize(
    ("module", "input_data", "input_format", "output_format", "dependency", "guidance"),
    [
        ("docx", b"document", "docx", "md", "python-docx", "pip install python-docx"),
        ("pypdf", b"document", "pdf", "md", "pypdf", "pip install pypdf"),
        ("reportlab", b"# Resume", "md", "pdf", "ReportLab", "pip install reportlab"),
        ("striprtf", b"{\\rtf1 text}", "rtf", "md", "striprtf", "pip install LFSDC[rtf]"),
        ("odf", b"document", "odt", "md", "odfpy", "pip install LFSDC[odt]"),
    ],
)
def test_in_memory_api_reports_missing_optional_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    module: str,
    input_data: bytes,
    input_format: str,
    output_format: str,
    dependency: str,
    guidance: str,
):
    original_import = builtins.__import__

    def import_without_optional_dependency(name, *args, **kwargs):
        if name == module or name.startswith(f"{module}."):
            raise ModuleNotFoundError(f"No module named {name!r}")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_optional_dependency)
    with pytest.raises(ImportError) as error:
        format_content(input_data, input_format, output_format)
    assert dependency in str(error.value)
    assert guidance in str(error.value)
