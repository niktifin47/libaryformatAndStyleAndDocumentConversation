import codecs
import html
import math
import re
import zlib
from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from types import MappingProxyType
from typing import BinaryIO
from xml.parsers import expat
from xml.sax.saxutils import escape
from zipfile import BadZipFile, ZipFile

from .color import OklchPalette
from .errors import (
    DocumentParseError,
    InvalidOptionError,
    MissingDependencyError,
    ResourceLimitError,
    UnsupportedFormatError,
)
from .models import (
    COLOR_SCHEMES,
    PRESETS,
    ColorScheme,
    Document,
    DocumentBlock,
    FormatCapability,
    ResourceLimits,
    Template,
)
from .parser import parse_html, parse_markdown, parse_rst, parse_tex
from .security import (
    HiddenCharacterFinding,
    inspect_document,
    remove_suspicious_characters,
    warn_if_suspicious,
)

_FORMAT_CAPABILITIES: Mapping[str, FormatCapability] = MappingProxyType(
    {
        ".md": FormatCapability(".md", can_read=True, can_write=True),
        ".cv": FormatCapability(".cv", can_read=True, can_write=True),
        ".txt": FormatCapability(".txt", can_read=True, can_write=False),
        ".html": FormatCapability(".html", can_read=True, can_write=True),
        ".rst": FormatCapability(".rst", can_read=True, can_write=False),
        ".tex": FormatCapability(".tex", can_read=True, can_write=False),
        ".rtf": FormatCapability(".rtf", can_read=True, can_write=False, read_extra="rtf"),
        ".odt": FormatCapability(".odt", can_read=True, can_write=False, read_extra="odt"),
        ".docx": FormatCapability(
            ".docx", can_read=True, can_write=True, read_extra="docx", write_extra="docx"
        ),
        ".pdf": FormatCapability(
            ".pdf", can_read=True, can_write=True, read_extra="pdf", write_extra="pdf"
        ),
    }
)
SUPPORTED_INPUT_FORMATS = frozenset(
    extension for extension, capability in _FORMAT_CAPABILITIES.items() if capability.can_read
)
SUPPORTED_OUTPUT_FORMATS = frozenset(
    extension for extension, capability in _FORMAT_CAPABILITIES.items() if capability.can_write
)
_SUPPORTED_INPUTS = SUPPORTED_INPUT_FORMATS
_SUPPORTED_OUTPUTS = SUPPORTED_OUTPUT_FORMATS
_MAX_ODT_SPACES_PER_ELEMENT = 1000
_MAX_ZIP_ENTRIES = 10_000
_MAX_ZIP_CENTRAL_DIRECTORY_BYTES = 16 * 1024 * 1024
_MAX_ZIP_COMPRESSION_RATIO = 900
_MAX_XML_DEPTH = 256


class _XmlDepthExceeded(Exception):
    pass


def _check_xml_depth(part: BinaryIO, suffix: str, name: str) -> None:
    format_name = suffix.removeprefix(".").upper()
    depth = 0
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def start_element(_name: str, _attributes: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > _MAX_XML_DEPTH:
            raise _XmlDepthExceeded

    def end_element(_name: str) -> None:
        nonlocal depth
        depth -= 1

    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element

    def reject_doctype(*_args: object) -> None:
        raise DocumentParseError(
            f"Could not read {format_name} document: XML DTDs are not supported."
        )

    parser.StartDoctypeDeclHandler = reject_doctype
    try:
        while chunk := part.read(64 * 1024):
            parser.Parse(chunk, False)
        parser.Parse(b"", True)
    except _XmlDepthExceeded as error:
        raise DocumentParseError(
            f"Could not read {format_name} document: XML nesting is deeper than "
            f"{_MAX_XML_DEPTH} levels."
        ) from error
    except expat.ExpatError as error:
        raise DocumentParseError(
            f"Could not read {format_name} document: {error}"
        ) from error


def _check_rtf_complexity(data: bytes) -> None:
    max_group_depth = 256
    max_control_word_length = 32
    depth = 0
    index = 0
    while index < len(data):
        byte = data[index]
        if byte == 0x5C:
            index += 1
            if index >= len(data):
                break
            if 0x41 <= data[index] <= 0x5A or 0x61 <= data[index] <= 0x7A:
                word_start = index
                while index < len(data) and (
                    0x41 <= data[index] <= 0x5A or 0x61 <= data[index] <= 0x7A
                ):
                    index += 1
                if index - word_start > max_control_word_length:
                    raise ResourceLimitError(
                        "RTF control word exceeds the maximum supported length "
                        f"({max_control_word_length} characters)."
                    )
                if index < len(data) and data[index] == 0x2D:
                    index += 1
                while index < len(data) and 0x30 <= data[index] <= 0x39:
                    index += 1
                if index < len(data) and data[index] == 0x20:
                    index += 1
            elif data[index] == 0x27:
                index = min(index + 3, len(data))
            else:
                index += 1
            continue
        if byte == 0x7B:
            depth += 1
            if depth > max_group_depth:
                raise ResourceLimitError(
                    f"RTF group nesting exceeds the maximum supported depth "
                    f"({max_group_depth})."
                )
        elif byte == 0x7D and depth:
            depth -= 1
        index += 1


def get_format_capabilities() -> Mapping[str, FormatCapability]:
    """Return immutable capabilities keyed by normalized format extension."""
    return _FORMAT_CAPABILITIES


def _resolve_template(
    preset: str | Template,
    color_scheme: str | ColorScheme | OklchPalette | None,
    font_family: str | None = None,
) -> tuple[Template, ColorScheme]:
    if isinstance(preset, Template):
        template = preset
    else:
        try:
            template = PRESETS[preset]
        except KeyError as error:
            raise InvalidOptionError(
                f"Unknown preset {preset!r}. Choose from: {', '.join(PRESETS)}"
            ) from error

    if font_family is not None:
        template = replace(template, font_family=font_family)
    if not template.font_family or not re.fullmatch(r"[A-Za-z0-9 ,'-]+", template.font_family):
        raise InvalidOptionError(
            "Font family must contain only letters, numbers, spaces, commas, apostrophes, or hyphens."
        )
    if (
        not math.isfinite(template.font_size_pt)
        or not math.isfinite(template.heading_size_pt)
        or template.font_size_pt <= 0
        or template.heading_size_pt <= 0
    ):
        raise InvalidOptionError("Font sizes must be positive finite numbers.")

    if isinstance(color_scheme, OklchPalette):
        colors = color_scheme.to_color_scheme()
    elif isinstance(color_scheme, ColorScheme):
        colors = color_scheme
    else:
        scheme_name = color_scheme or template.color_scheme
        try:
            colors = COLOR_SCHEMES[scheme_name]
        except KeyError as error:
            raise InvalidOptionError(
                f"Unknown color scheme {scheme_name!r}. Choose from: {', '.join(COLOR_SCHEMES)}"
            ) from error
    for color in (colors.text, colors.heading, colors.accent, colors.background):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise InvalidOptionError(
                "Color values must be six-digit hexadecimal colors, such as #17365d."
            )
    return template, colors


def _normalize_suffix(format_name: str) -> str:
    suffix = format_name.lower()
    if not suffix:
        return ""
    return suffix if suffix.startswith(".") else f".{suffix}"


def _read_input_bytes(stream: BinaryIO, max_bytes: int | None) -> bytes:
    """Read one byte past the limit for size checks without allocating the entire budget."""
    if max_bytes is None:
        return stream.read()

    data = BytesIO()
    remaining = max_bytes + 1
    while remaining:
        chunk = stream.read(min(remaining, 64 * 1024))
        if not chunk:
            break
        data.write(chunk)
        remaining -= len(chunk)
    return data.getvalue()


def _check_input_size(size: int, suffix: str, limits: ResourceLimits | None) -> None:
    if limits and limits.max_input_bytes is not None and size > limits.max_input_bytes:
        raise ResourceLimitError(
            f"{suffix.upper()} input exceeds configured max_input_bytes "
            f"({limits.max_input_bytes})."
        )


def _check_text_size(size: int, suffix: str, limits: ResourceLimits | None) -> None:
    if limits and limits.max_text_chars is not None and size > limits.max_text_chars:
        raise ResourceLimitError(
            f"{suffix.upper()} input extracts more than the configured "
            f"max_text_chars ({limits.max_text_chars})."
        )


def _check_zip_directory_limits(source: Path | BinaryIO, suffix: str) -> None:
    if isinstance(source, Path):
        with source.open("rb") as stream:
            _check_zip_directory_stream(stream, suffix)
    else:
        _check_zip_directory_stream(source, suffix)


def _check_zip_directory_stream(stream: BinaryIO, suffix: str) -> None:
    format_name = suffix.removeprefix(".").upper()
    position = stream.tell()
    try:
        stream.seek(0, 2)
        file_size = stream.tell()
        tail_size = min(file_size, 22 + 0xFFFF)
        stream.seek(file_size - tail_size)
        tail = stream.read(tail_size)
        # Match ZipFile's fast path for a footer without a comment.
        end_relative = (
            len(tail) - 22
            if len(tail) >= 22 and tail[-22:-18] == b"PK\x05\x06" and tail[-2:] == b"\0\0"
            else tail.rfind(b"PK\x05\x06")
        )
        if end_relative < 0 or end_relative + 22 > len(tail):
            raise DocumentParseError(f"Could not read {format_name} document: missing ZIP end record.")

        end_offset = file_size - tail_size + end_relative
        end_record = tail[end_relative : end_relative + 22]
        entries = int.from_bytes(end_record[10:12], "little")
        directory_size = int.from_bytes(end_record[12:16], "little")
        directory_offset = int.from_bytes(end_record[16:20], "little")
        directory_end = end_offset

        if end_offset >= 20:
            stream.seek(end_offset - 20)
            locator = stream.read(20)
        else:
            locator = b""
        if locator[:4] == b"PK\x06\x07":
            locator_offset = end_offset - 20
            zip64_offset = int.from_bytes(locator[8:16], "little")
            candidates = {zip64_offset, locator_offset - 56}
            zip64_position = None
            for candidate in candidates:
                if candidate < 0 or candidate + 56 > locator_offset:
                    continue
                stream.seek(candidate)
                header = stream.read(56)
                if header[:4] != b"PK\x06\x06":
                    continue
                record_size = int.from_bytes(header[4:12], "little")
                if record_size >= 44 and candidate + 12 + record_size == locator_offset:
                    if zip64_position is not None:
                        raise DocumentParseError(
                            f"Could not read {format_name} document: ambiguous ZIP64 end record."
                        )
                    zip64_position = candidate
                    entries = int.from_bytes(header[32:40], "little")
                    directory_size = int.from_bytes(header[40:48], "little")
                    directory_offset = int.from_bytes(header[48:56], "little")
            if zip64_position is None:
                raise DocumentParseError(
                    f"Could not read {format_name} document: malformed ZIP64 end record."
                )
            directory_end = zip64_position

        if entries > _MAX_ZIP_ENTRIES:
            raise ResourceLimitError(
                f"{format_name} ZIP exceeds maximum entry count ({_MAX_ZIP_ENTRIES})."
            )
        if directory_size > _MAX_ZIP_CENTRAL_DIRECTORY_BYTES:
            raise ResourceLimitError(
                f"{format_name} ZIP central directory exceeds maximum size "
                f"({_MAX_ZIP_CENTRAL_DIRECTORY_BYTES} bytes)."
            )
        directory_start = directory_end - directory_size
        # A prepended file can shift the directory forward, never backward.
        if directory_start < directory_offset:
            raise DocumentParseError(
                f"Could not read {format_name} document: malformed ZIP central directory."
            )
        stream.seek(directory_start)
        directory = stream.read(directory_size)
        if len(directory) != directory_size:
            raise DocumentParseError(
                f"Could not read {format_name} document: truncated ZIP central directory."
            )

        offset = 0
        actual_entries = 0
        while offset < len(directory):
            if directory[offset : offset + 4] == b"PK\x05\x05":
                if offset + 6 > len(directory):
                    break
                signature_size = int.from_bytes(directory[offset + 4 : offset + 6], "little")
                if offset + 6 + signature_size == len(directory):
                    offset = len(directory)
                    break
            if (
                offset + 46 > len(directory)
                or directory[offset : offset + 4] != b"PK\x01\x02"
            ):
                raise DocumentParseError(
                    f"Could not read {format_name} document: malformed ZIP central directory."
                )
            name_size = int.from_bytes(directory[offset + 28 : offset + 30], "little")
            extra_size = int.from_bytes(directory[offset + 30 : offset + 32], "little")
            comment_size = int.from_bytes(directory[offset + 32 : offset + 34], "little")
            offset += 46 + name_size + extra_size + comment_size
            if offset > len(directory):
                raise DocumentParseError(
                    f"Could not read {format_name} document: truncated ZIP central directory."
                )
            actual_entries += 1
            if actual_entries > _MAX_ZIP_ENTRIES:
                raise ResourceLimitError(
                    f"{format_name} ZIP exceeds maximum entry count ({_MAX_ZIP_ENTRIES})."
                )
        if offset != len(directory) or actual_entries != entries:
            raise DocumentParseError(
                f"Could not read {format_name} document: inconsistent ZIP central directory."
            )
    except (DocumentParseError, ResourceLimitError):
        raise
    except (OSError, OverflowError, ValueError) as error:
        raise DocumentParseError(
            f"Could not read {format_name} document: {error}"
        ) from error
    finally:
        stream.seek(position)


def _check_decompressed_xml_parts(
    source: Path | BinaryIO, suffix: str, limits: ResourceLimits | None
) -> None:
    part_limit = limits.max_decompressed_bytes if limits else None
    total_limit = limits.max_total_decompressed_bytes if limits else None

    try:
        with ZipFile(source) as archive:
            entries = archive.infolist()
            for info in entries:
                if info.file_size and (
                    info.compress_size == 0
                    or info.file_size > info.compress_size * _MAX_ZIP_COMPRESSION_RATIO
                ):
                    raise ResourceLimitError(
                        f"{suffix.upper()} part {info.filename} exceeds the maximum "
                        f"ZIP compression ratio ({_MAX_ZIP_COMPRESSION_RATIO}:1)."
                    )

            if part_limit is None and total_limit is None:
                xml_parts = (
                    info
                    for info in entries
                    if info.filename.lower().endswith((".xml", ".rels"))
                )
                for info in xml_parts:
                    with archive.open(info) as part:
                        _check_xml_depth(part, suffix, info.filename)
                return

            if total_limit is not None:
                declared_total = 0
                for info in entries:
                    if info.file_size > total_limit - declared_total:
                        raise ResourceLimitError(
                            f"{suffix.upper()} ZIP exceeds configured "
                            f"max_total_decompressed_bytes ({total_limit})."
                        )
                    declared_total += info.file_size

            actual_total = 0
            for info in entries:
                is_xml_part = info.filename.lower().endswith((".xml", ".rels"))
                if not is_xml_part and total_limit is None:
                    continue
                current_part_limit = part_limit if is_xml_part else None
                if current_part_limit is not None and info.file_size > current_part_limit:
                    raise ResourceLimitError(
                        f"{suffix.upper()} part {info.filename} exceeds configured "
                        f"max_decompressed_bytes ({current_part_limit})."
                    )
                if is_xml_part:
                    with archive.open(info) as part:
                        _check_xml_depth(part, suffix, info.filename)
                if (
                    total_limit is not None
                    and info.file_size > total_limit - actual_total
                ):
                    raise ResourceLimitError(
                        f"{suffix.upper()} ZIP exceeds configured "
                        f"max_total_decompressed_bytes ({total_limit})."
                    )

                part_total = 0
                with archive.open(info) as part:
                    while True:
                        read_limit = 64 * 1024
                        if current_part_limit is not None:
                            read_limit = min(
                                read_limit, current_part_limit - part_total + 1
                            )
                        if total_limit is not None:
                            read_limit = min(
                                read_limit, total_limit - actual_total + 1
                            )
                        chunk = part.read(read_limit)
                        if not chunk:
                            break
                        part_total += len(chunk)
                        actual_total += len(chunk)
                        if (
                            current_part_limit is not None
                            and part_total > current_part_limit
                        ):
                            raise ResourceLimitError(
                                f"{suffix.upper()} part {info.filename} exceeds configured "
                                f"max_decompressed_bytes ({current_part_limit})."
                            )
                        if total_limit is not None and actual_total > total_limit:
                            raise ResourceLimitError(
                                f"{suffix.upper()} ZIP exceeds configured "
                                f"max_total_decompressed_bytes ({total_limit})."
                            )
    except ResourceLimitError:
        raise
    except (BadZipFile, EOFError, NotImplementedError, RuntimeError, zlib.error) as error:
        format_name = suffix.removeprefix(".").upper()
        raise DocumentParseError(
            f"Could not read {format_name} document: {error}"
        ) from error


def _check_document_text_size(
    document: Document, suffix: str, limits: ResourceLimits | None
) -> None:
    _check_text_size(sum(len(block.text) for block in document.blocks), suffix, limits)


def _decode_text_input(data: bytes, suffix: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise DocumentParseError(
            f"Could not decode {suffix.upper()} document as UTF-8 at byte offset {error.start}."
        ) from error


def _read_text_input(path: Path, suffix: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise DocumentParseError(
            f"Could not decode {suffix.upper()} document as UTF-8 at byte offset {error.start}."
        ) from error


def _validate_pdf_envelope(source: Path | BinaryIO) -> None:
    if isinstance(source, Path):
        with source.open("rb") as stream:
            header = stream.read(1024)
            size = stream.seek(0, 2)
            stream.seek(max(0, size - 1024))
            trailer = stream.read()
    else:
        position = source.tell()
        try:
            header = source.read(1024)
            source.seek(0, 2)
            source.seek(max(0, source.tell() - 1024))
            trailer = source.read()
        finally:
            source.seek(position)

    if b"%PDF-" not in header:
        raise DocumentParseError("Could not read PDF document: missing %PDF- header.")
    if b"%%EOF" not in trailer:
        raise DocumentParseError("Could not read PDF document: missing %%EOF marker.")


def _load_binary_document(
    source: Path | BinaryIO, suffix: str, limits: ResourceLimits | None = None
) -> Document:
    if suffix == ".docx":
        try:
            from docx import Document as WordDocument
            from docx.opc.constants import RELATIONSHIP_TYPE as RT
            from docx.opc.exceptions import PackageNotFoundError
            from docx.oxml.ns import qn
            from docx.table import Table
            from docx.text.paragraph import Paragraph
            from lxml.etree import XMLSyntaxError
        except ImportError as error:
            raise MissingDependencyError(
                "Reading DOCX requires python-docx. Install it with `pip install python-docx`.",
                "python-docx",
            ) from error

        try:
            _check_zip_directory_limits(source, suffix)
            _check_decompressed_xml_parts(source, suffix, limits)
            word_document = WordDocument(source)
        except KeyError as error:
            raise DocumentParseError(
                "Could not read DOCX document: missing required package entry."
            ) from error
        except (BadZipFile, PackageNotFoundError, XMLSyntaxError) as error:
            raise DocumentParseError(f"Could not read DOCX document: {error}") from error

        # The numbering_part property tries to create a part when none was supplied.
        try:
            numbering_part = word_document.part.part_related_by(RT.NUMBERING)
        except KeyError:
            abstract_numbers = numbers = ()
        else:
            abstract_numbers = numbering_part.element.findall(qn("w:abstractNum"))
            numbers = numbering_part.element.findall(qn("w:num"))

        numbering = {}
        abstract_levels = {}
        for abstract in abstract_numbers:
            abstract_id = abstract.get(qn("w:abstractNumId"))
            if abstract_id is None:
                continue
            levels = {}
            for level in abstract.findall(qn("w:lvl")):
                level_id = level.get(qn("w:ilvl"), "0")
                num_format = level.find(qn("w:numFmt"))
                start = level.find(qn("w:start"))
                try:
                    start_value = int(start.get(qn("w:val"))) if start is not None else 1
                except (TypeError, ValueError):
                    start_value = 1
                levels[level_id] = (
                    num_format.get(qn("w:val")) if num_format is not None else None,
                    start_value,
                )
            abstract_levels[abstract_id] = levels
        for number in numbers:
            num_id = number.get(qn("w:numId"))
            abstract_id_element = number.find(qn("w:abstractNumId"))
            if num_id is None or abstract_id_element is None:
                continue
            abstract_id = abstract_id_element.get(qn("w:val"))
            levels = dict(abstract_levels.get(abstract_id, {}))
            for override in number.findall(qn("w:lvlOverride")):
                level_id = override.get(qn("w:ilvl"), "0")
                level = override.find(qn("w:lvl"))
                existing_format, existing_start = levels.get(level_id, (None, 1))
                num_format = level.find(qn("w:numFmt")) if level is not None else None
                start = level.find(qn("w:start")) if level is not None else None
                start_override = override.find(qn("w:startOverride"))
                try:
                    start_value = int(
                        start_override.get(qn("w:val"))
                        if start_override is not None
                        else start.get(qn("w:val"))
                        if start is not None
                        else existing_start
                    )
                except (TypeError, ValueError):
                    start_value = existing_start
                levels[level_id] = (
                    num_format.get(qn("w:val")) if num_format is not None else existing_format,
                    start_value,
                )
            for level_id, (num_format, start_value) in levels.items():
                numbering[(num_id, level_id)] = (
                    "list_item" if num_format == "bullet" else "ordered_item",
                    start_value,
                )
        def iter_paragraphs():
            for item in word_document.iter_inner_content():
                if isinstance(item, Paragraph):
                    yield item
                elif isinstance(item, Table):
                    for row in item.rows:
                        for cell in row.cells:
                            yield from cell.paragraphs

        blocks = []
        text_size = 0
        for paragraph in iter_paragraphs():
            if not paragraph.text.strip():
                continue
            text_size += len(paragraph.text)
            _check_text_size(text_size, suffix, limits)
            style = paragraph.style.name.lower()
            if style.startswith("heading"):
                match = re.search(r"\d+", style)
                level = min(int(match.group()) if match else 1, 6)
                kind = f"heading{level}"
            else:
                properties = paragraph._p.pPr
                number_properties = properties.numPr if properties is not None else None
                if number_properties is None:
                    style_properties = paragraph.style._element.pPr
                    number_properties = (
                        style_properties.numPr if style_properties is not None else None
                    )
                num_id = (
                    str(number_properties.numId.val)
                    if number_properties is not None and number_properties.numId is not None
                    else None
                )
                level_id = (
                    str(number_properties.ilvl.val)
                    if number_properties is not None and number_properties.ilvl is not None
                    else "0"
                )
                definition = numbering.get((num_id, level_id)) if num_id is not None else None
                if definition is not None:
                    kind = definition[0]
                elif "list" in style or number_properties is not None:
                    kind = (
                        "ordered_item"
                        if "number" in style or "ordered" in style
                        else "list_item"
                    )
                else:
                    kind = "paragraph"

                list_group = (
                    num_id
                    if definition is not None and kind in {"list_item", "ordered_item"}
                    else None
                )
                list_start = None
                if kind == "ordered_item" and definition is not None:
                    previous = blocks[-1] if blocks else None
                    if (
                        previous is None
                        or previous.kind != kind
                        or previous.list_group != list_group
                    ):
                        list_start = definition[1]
                blocks.append(
                    DocumentBlock(kind, paragraph.text, list_group=list_group, list_start=list_start)
                )
                continue
            blocks.append(DocumentBlock(kind, paragraph.text))
        return Document(tuple(blocks))

    if suffix == ".rtf":
        try:
            from striprtf.striprtf import rtf_to_text
        except ImportError as error:
            raise MissingDependencyError(
                "Reading RTF requires striprtf. Install it with `pip install LFSDC[rtf]`.",
                "striprtf",
            ) from error
        raw = source.read_bytes() if isinstance(source, Path) else source.read()
        _check_rtf_complexity(raw)
        codepage_pattern = re.compile(rb"ansicpg(\d+)")
        normalized = bytearray()
        copied = 0
        index = 0
        encoding = "cp1252"
        has_declared_codepage = False
        changed = False
        while index < len(raw):
            if raw[index] != 0x5c:
                index += 1
                continue
            slash_start = index
            while index < len(raw) and raw[index] == 0x5c:
                index += 1
            slash_count = index - slash_start
            if slash_count % 2 == 0:
                continue
            match = codepage_pattern.match(raw, index)
            if match is None:
                continue
            declared_encoding = f"cp{match.group(1).decode('ascii')}"
            try:
                codecs.lookup(declared_encoding)
            except LookupError:
                if not has_declared_codepage:
                    encoding = "cp1252"
                normalized.extend(raw[copied : index - 1])
                normalized.extend(b"\\ansicpg1252")
                copied = match.end()
                changed = True
            else:
                if not has_declared_codepage:
                    encoding = declared_encoding
            has_declared_codepage = True
            index = match.end()
        if changed:
            normalized.extend(raw[copied:])
            raw = bytes(normalized)
        try:
            rtf_text = raw.decode(encoding, errors="replace")
        except LookupError:
            rtf_text = raw.decode("cp1252", errors="replace")
            encoding = "cp1252"
        try:
            text = rtf_to_text(rtf_text, encoding=encoding, errors="replace")
        except TypeError:
            text = rtf_to_text(rtf_text, encoding=encoding)
        except Exception as error:
            raise DocumentParseError(f"Could not read RTF document: {error}") from error
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"[ \t]+\n", "\n", text)
        return parse_markdown(text)

    if suffix == ".odt":
        try:
            from xml.parsers.expat import ExpatError
            from xml.sax import SAXException, handler

            from defusedxml.common import DefusedXmlException
            from defusedxml.sax import make_parser
            from odf.namespaces import TEXTNS
            from odf.opendocument import load
        except ImportError as error:
            raise MissingDependencyError(
                "Reading ODT requires odfpy. Install it with `pip install LFSDC[odt]`.",
                "odfpy",
            ) from error
        try:
            _check_zip_directory_limits(source, suffix)
            _check_decompressed_xml_parts(source, suffix, limits)
            parser = make_parser()
            parser.setFeature(handler.feature_namespaces, 1)
            parser.setFeature(handler.feature_external_ges, 0)
            parser.setContentHandler(handler.ContentHandler())
            parser.setErrorHandler(handler.ErrorHandler())
            with ZipFile(source) as archive:
                parser.parse(archive.open("content.xml"))
            odt_document = load(str(source)) if isinstance(source, Path) else load(source)
        except (BadZipFile, DefusedXmlException, ExpatError, KeyError, SAXException) as error:
            raise DocumentParseError(f"Could not read ODT document: {error}") from error
        blocks = []

        def extract_text(element: object) -> str:
            text_parts = []
            for child in getattr(element, "childNodes", ()):
                if child.nodeType == child.TEXT_NODE:
                    text_parts.append(child.data)
                elif child.nodeType == child.ELEMENT_NODE:
                    qname = getattr(child, "qname", (None, None))
                    if qname == (TEXTNS, "s"):
                        raw_count = child.getAttribute("c")
                        try:
                            count = int(raw_count) if raw_count else 1
                        except ValueError:
                            count = 1
                        text_parts.append(
                            " " * min(max(count, 0), _MAX_ODT_SPACES_PER_ELEMENT)
                        )
                    elif qname == (TEXTNS, "tab"):
                        text_parts.append("\t")
                    elif qname == (TEXTNS, "line-break"):
                        text_parts.append("\n")
                    else:
                        text_parts.append(extract_text(child))
            return "".join(text_parts)

        def append_text_blocks(element: object) -> None:
            for child in getattr(element, "childNodes", ()):
                tag = getattr(child, "qname", (None, None))[1]
                if tag in {"h", "p"}:
                    text = extract_text(child).strip()
                    if text:
                        if tag == "h":
                            level = int(child.getAttribute("outlinelevel") or "1")
                            kind = f"heading{min(level, 6)}"
                        else:
                            kind = "paragraph"
                        blocks.append(DocumentBlock(kind, text))
                else:
                    append_text_blocks(child)

        append_text_blocks(odt_document.text)
        return Document(tuple(blocks))

    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as error:
        raise MissingDependencyError(
            "Reading PDF requires pypdf. Install it with `pip install pypdf`.",
            "pypdf",
        ) from error

    try:
        _validate_pdf_envelope(source)
        reader = PdfReader(source)
        if reader.is_encrypted:
            raise DocumentParseError(
                "Could not read PDF document: encrypted PDFs are not supported."
            )
        pages = reader.pages
        if limits and limits.max_pdf_pages is not None and len(pages) > limits.max_pdf_pages:
            raise ResourceLimitError(
                f"PDF contains {len(pages)} pages; configured max_pdf_pages is "
                f"{limits.max_pdf_pages}."
            )
        page_text = []
        text_size = 0
        for page in pages:
            extracted = page.extract_text() or ""
            text_size += len(extracted)
            _check_text_size(text_size, suffix, limits)
            page_text.append(extracted)
        text = "\n\n".join(page_text)
    except DocumentParseError:
        raise
    except ResourceLimitError:
        raise
    except PdfReadError as error:
        raise DocumentParseError(f"Could not read PDF document: {error}") from error
    return parse_markdown(text)


def _load_document(
    path: Path, limits: ResourceLimits | None = None, input_format: str | None = None
) -> Document:
    suffix = path.suffix.lower() if input_format is None else _normalize_suffix(input_format)
    if suffix not in _SUPPORTED_INPUTS:
        raise UnsupportedFormatError(f"Unsupported input format {suffix or '(no extension)'!r}.")

    try:
        if limits and limits.max_input_bytes is not None:
            with path.open("rb") as source:
                data = _read_input_bytes(source, limits.max_input_bytes)
            _check_input_size(len(data), suffix, limits)
            if suffix in _TEXT_FORMATS or suffix == ".rtf":
                document = _load_text_document_from_bytes(data, suffix)
            else:
                document = _load_binary_document(BytesIO(data), suffix, limits)
        elif suffix in _TEXT_FORMATS:
            document = _parse_text_input(_read_text_input(path, suffix), suffix)
        elif suffix == ".rtf":
            with path.open("rb") as source:
                document = _load_binary_document(source, suffix, limits)
        else:
            document = _load_binary_document(path, suffix, limits)
    except DocumentParseError as error:
        raise DocumentParseError(f"{error} (input: {path})") from error
    except ResourceLimitError as error:
        raise ResourceLimitError(f"{error} (input: {path})") from error
    try:
        _check_document_text_size(document, suffix, limits)
    except ResourceLimitError as error:
        raise ResourceLimitError(f"{error} (input: {path})") from error
    return document


def inspect_file(
    path: str | Path,
    resource_limits: ResourceLimits | None = None,
    *,
    input_format: str | None = None,
) -> tuple[HiddenCharacterFinding, ...]:
    """Scan for suspicious invisible/control characters; formats default to the file extension."""
    return inspect_document(_load_document(Path(path), resource_limits, input_format))


def _inline_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped)
    escaped = re.sub(r"`(.+?)`", r"<code>\1</code>", escaped)
    return escaped


def _render_html(document: Document, template: Template, colors: ColorScheme) -> str:
    output = []
    list_kind = None
    list_group = None
    for block in document.blocks:
        if block.kind in {"list_item", "ordered_item"}:
            next_list_kind = "ol" if block.kind == "ordered_item" else "ul"
            if list_kind != next_list_kind or list_group != block.list_group:
                if list_kind:
                    output.append(f"</{list_kind}>")
                start = (
                    f' start="{block.list_start}"'
                    if next_list_kind == "ol" and block.list_start not in {None, 1}
                    else ""
                )
                output.append(f"<{next_list_kind}{start}>")
                list_kind = next_list_kind
                list_group = block.list_group
            output.append(f"<li>{_inline_html(block.text)}</li>")
            continue
        if list_kind:
            output.append(f"</{list_kind}>")
            list_kind = None
            list_group = None
        if block.kind.startswith("heading"):
            level = int(block.kind.removeprefix("heading"))
            output.append(f"<h{level}>{_inline_html(block.text)}</h{level}>")
        else:
            output.append(f"<p>{_inline_html(block.text)}</p>")
    if list_kind:
        output.append(f"</{list_kind}>")

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Formatted document</title>
  <style>
    body {{ background: {colors.background}; color: {colors.text}; font-family: {template.font_family}, sans-serif;
           font-size: {template.font_size_pt}pt; line-height: 1.5; max-width: 760px; margin: 3rem auto; padding: 0 1rem; }}
    h1, h2, h3, h4, h5, h6 {{ color: {colors.heading}; font-family: {template.font_family}, sans-serif; }}
    a, strong {{ color: {colors.accent}; }}
    code {{ background: #f3f4f6; padding: 0.1em 0.25em; }}
  </style>
</head>
<body>
{chr(10).join(output)}
</body>
</html>
"""


_MARKDOWN_PUNCTUATION = frozenset(r"""!"#$%&'()*+,-./:;<=>?@[\]^_`{|}~""")


def _escape_markdown_text(text: str) -> str:
    return "".join(f"\\{character}" if character in _MARKDOWN_PUNCTUATION else character for character in text)


def _render_markdown(document: Document, escape_markup: bool = False) -> str:
    output = []
    list_kind = None
    list_group = None
    ordered_number = 0
    for block in document.blocks:
        text = _escape_markdown_text(block.text) if escape_markup else block.text
        if block.kind in {"list_item", "ordered_item"}:
            next_list_kind = block.kind
            if list_kind != next_list_kind or list_group != block.list_group:
                if list_kind:
                    output.append("")
                list_kind = next_list_kind
                list_group = block.list_group
                ordered_number = (block.list_start or 1) - 1
            if block.kind == "ordered_item":
                ordered_number += 1
                output.append(f"{ordered_number}. {text}")
            else:
                output.append(f"- {text}")
            continue
        if list_kind:
            output.append("")
            list_kind = None
            list_group = None
        if block.kind.startswith("heading"):
            level = int(block.kind.removeprefix("heading"))
            output.extend(("#" * level + " " + text, ""))
        else:
            output.extend((text, ""))
    return "\n".join(output).rstrip() + ("\n" if output else "")


def _strong_spans(text: str) -> list[tuple[str, bool]]:
    spans = []
    position = 0
    while position < len(text):
        start = text.find("**", position)
        if start < 0:
            spans.append((text[position:], False))
            break
        end = text.find("**", start + 3)
        newline = text.find("\n", start + 2, end if end >= 0 else len(text))
        if newline >= 0:
            spans.append((text[position : newline + 1], False))
            position = newline + 1
        elif end < 0:
            spans.append((text[position:], False))
            break
        else:
            if start > position:
                spans.append((text[position:start], False))
            spans.append((text[start + 2 : end], True))
            position = end + 2
    return spans


def _render_docx(
    document: Document, template: Template, colors: ColorScheme, output_path: Path | BinaryIO
) -> None:
    try:
        from docx import Document as WordDocument
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Inches, Pt, RGBColor
    except ImportError as error:
        raise MissingDependencyError(
            "Writing DOCX requires python-docx. Install it with `pip install python-docx`.",
            "python-docx",
        ) from error

    word_document = WordDocument()
    if colors.background.lower() != "#ffffff":
        background = OxmlElement("w:background")
        background.set(qn("w:color"), colors.background[1:].upper())
        word_document._element.insert(0, background)
    section = word_document.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    style = word_document.styles["Normal"]
    style.font.name = template.font_family
    style.font.size = Pt(template.font_size_pt)
    style.font.color.rgb = RGBColor.from_string(colors.text.lstrip("#"))
    for level in range(1, 7):
        heading_style = word_document.styles[f"Heading {level}"]
        heading_style.font.name = template.font_family
        heading_style.font.size = Pt(
            max(template.heading_size_pt - 2 * (level - 1), template.font_size_pt)
        )
        heading_style.font.color.rgb = RGBColor.from_string(colors.heading.lstrip("#"))

    numbering = word_document.part.numbering_part.element
    number_style = word_document.styles["List Number"]._element.pPr.numPr
    number_style_id = number_style.numId.val
    abstract_num_id = numbering.num_having_numId(number_style_id).abstractNumId.val
    ordered_num_id = None
    ordered_group = None
    in_ordered_list = False
    for block in document.blocks:
        if block.kind == "list_item":
            in_ordered_list = False
            paragraph = word_document.add_paragraph(style="List Bullet")
        elif block.kind == "ordered_item":
            if not in_ordered_list or ordered_group != block.list_group:
                number = numbering.add_num(abstract_num_id)
                ordered_num_id = number.numId
                start = block.list_start or 1
                if start != 1:
                    number.add_lvlOverride(0).add_startOverride(start)
                ordered_group = block.list_group
            in_ordered_list = True
            paragraph = word_document.add_paragraph(style="List Number")
            num_pr = paragraph._p.get_or_add_pPr().get_or_add_numPr()
            num_pr.get_or_add_ilvl().val = 0
            num_pr.get_or_add_numId().val = ordered_num_id
        elif block.kind.startswith("heading"):
            in_ordered_list = False
            level = min(int(block.kind.removeprefix("heading")), 6)
            paragraph = word_document.add_paragraph(style=f"Heading {level}")
        else:
            in_ordered_list = False
            paragraph = word_document.add_paragraph()
        for text, strong in _strong_spans(block.text):
            run = paragraph.add_run(text)
            if strong:
                run.bold = True
                run.font.color.rgb = RGBColor.from_string(colors.accent[1:])
    word_document.save(output_path)


def _render_pdf(
    document: Document, template: Template, colors: ColorScheme, output_path: Path | BinaryIO
) -> None:
    try:
        from reportlab.lib import colors as pdf_colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError as error:
        raise MissingDependencyError(
            "Writing PDF requires ReportLab. Install it with `pip install reportlab`.",
            "reportlab",
        ) from error

    font_name = "Times-Roman" if "times" in template.font_family.lower() else "Helvetica"
    bold_font_name = "Times-Bold" if font_name == "Times-Roman" else "Helvetica-Bold"
    styles = getSampleStyleSheet()
    body_style = ParagraphStyle(
        "DocumentBody",
        parent=styles["BodyText"],
        fontName=font_name,
        fontSize=template.font_size_pt,
        textColor=pdf_colors.HexColor(colors.text),
        leading=template.font_size_pt * 1.4,
        alignment=TA_LEFT,
    )
    story = []
    ordered_number = 0
    ordered_group = None
    def pdf_markup(text: str) -> str:
        return "".join(
            f'<font color="{colors.accent}"><b>{escape(part)}</b></font>'
            if strong else escape(part)
            for part, strong in _strong_spans(text)
        )

    for block in document.blocks:
        if block.kind.startswith("heading"):
            ordered_number = 0
            ordered_group = None
            level = min(int(block.kind.removeprefix("heading")), 6)
            heading_style = ParagraphStyle(
                f"DocumentHeading{level}",
                parent=body_style,
                fontName=bold_font_name,
                fontSize=max(template.heading_size_pt - 2 * (level - 1), template.font_size_pt),
                textColor=pdf_colors.HexColor(colors.heading),
                spaceBefore=10,
                spaceAfter=6,
            )
            story.append(Paragraph(pdf_markup(block.text), heading_style))
        elif block.kind in {"list_item", "ordered_item"}:
            if block.kind == "ordered_item":
                if ordered_group != block.list_group:
                    ordered_number = (block.list_start or 1) - 1
                    ordered_group = block.list_group
                ordered_number += 1
                marker = f"{ordered_number}."
            else:
                ordered_number = 0
                ordered_group = None
                # ReportLab's WinAnsi bullet can extract as U+007F; Symbol round-trips as U+2022.
                marker = '<font name="Symbol">&bull;</font>'
            story.append(Paragraph(f"{marker} {pdf_markup(block.text)}", body_style))
            story.append(Spacer(1, 3))
        else:
            ordered_number = 0
            ordered_group = None
            story.append(Paragraph(pdf_markup(block.text), body_style))
            story.append(Spacer(1, 6))
    target = str(output_path) if isinstance(output_path, Path) else output_path
    if colors.background.lower() == "#ffffff":
        SimpleDocTemplate(target, pagesize=LETTER).build(story)
    else:
        def draw_background(canvas, document):
            canvas.saveState()
            canvas.setFillColor(pdf_colors.HexColor(colors.background))
            canvas.rect(0, 0, *document.pagesize, fill=1, stroke=0)
            canvas.restoreState()

        SimpleDocTemplate(target, pagesize=LETTER).build(
            story, onFirstPage=draw_background, onLaterPages=draw_background
        )


def render_document(
    document: Document,
    output_format: str,
    preset: str | Template = "formal",
    color_scheme: str | ColorScheme | OklchPalette | None = None,
    font_family: str | None = None,
) -> str | None:
    """Render parsed blocks as Markdown, CV, or HTML.

    Use format_content or format_file to render a binary format such as DOCX or PDF.
    """
    suffix = _normalize_suffix(output_format) or "."
    if suffix not in _SUPPORTED_OUTPUTS:
        raise UnsupportedFormatError(
            f"Unsupported output format {suffix!r}. Choose from: {', '.join(sorted(_SUPPORTED_OUTPUTS))}"
        )

    template, colors = _resolve_template(preset, color_scheme, font_family)
    if suffix in {".md", ".cv"}:
        return _render_markdown(document)
    if suffix == ".html":
        return _render_html(document, template, colors)
    raise UnsupportedFormatError(
        f"Output format {suffix!r} produces binary data. Use format_content() or format_file()."
    )


def format_content(
    input_data: str | bytes,
    input_format: str,
    output_format: str,
    preset: str | Template = "formal",
    color_scheme: str | ColorScheme | OklchPalette | None = None,
    font_family: str | None = None,
    remove_hidden_characters: bool = False,
    resource_limits: ResourceLimits | None = None,
) -> str | bytes:
    """Convert in-memory content without touching the filesystem.

    Text input formats accept either a string or UTF-8 bytes. DOCX, ODT, PDF, and
    RTF inputs require bytes. Markdown, CV, and HTML outputs are strings; DOCX
    and PDF outputs are bytes. Use get_format_capabilities to check optional extras.
    Suspicious characters are preserved unless remove_hidden_characters is set.
    """
    input_suffix = _normalize_suffix(input_format)
    output_suffix = _normalize_suffix(output_format)
    if input_suffix not in _SUPPORTED_INPUTS:
        raise UnsupportedFormatError(
            f"Unsupported input format {input_suffix or '(no extension)'!r}."
        )
    if output_suffix not in _SUPPORTED_OUTPUTS:
        raise UnsupportedFormatError(
            f"Unsupported output format {output_suffix or '(no extension)'!r}. "
            f"Choose from: {', '.join(sorted(_SUPPORTED_OUTPUTS))}"
        )

    if not isinstance(input_data, (str, bytes)):
        raise TypeError("input_data must be str or bytes.")
    input_size = len(input_data.encode("utf-8")) if isinstance(input_data, str) else len(input_data)
    _check_input_size(input_size, input_suffix, resource_limits)
    if isinstance(input_data, str):
        if input_suffix not in _TEXT_FORMATS:
            raise TypeError(f"Input for {input_suffix} must be bytes.")
        document = _parse_text_input(input_data, input_suffix)
    elif isinstance(input_data, bytes):
        if input_suffix in _TEXT_FORMATS or input_suffix == ".rtf":
            document = _load_text_document_from_bytes(input_data, input_suffix)
        else:
            document = _load_binary_document(BytesIO(input_data), input_suffix, resource_limits)
    _check_document_text_size(document, input_suffix, resource_limits)
    warn_if_suspicious(document)
    if remove_hidden_characters:
        document = remove_suspicious_characters(document)
    template, colors = _resolve_template(preset, color_scheme, font_family)
    if output_suffix in {".md", ".cv"}:
        return _render_markdown(document, escape_markup=input_suffix not in {".md", ".cv"})
    if output_suffix == ".html":
        return _render_html(document, template, colors)

    output = BytesIO()
    if output_suffix == ".docx":
        _render_docx(document, template, colors, output)
    else:
        _render_pdf(document, template, colors, output)
    return output.getvalue()


def format_file(
    input_path: str | Path,
    output_path: str | Path,
    preset: str | Template = "formal",
    color_scheme: str | ColorScheme | OklchPalette | None = None,
    font_family: str | None = None,
    remove_hidden_characters: bool = False,
    resource_limits: ResourceLimits | None = None,
    *,
    input_format: str | None = None,
    output_format: str | None = None,
) -> Path:
    """Format a file; formats default to path extensions. Constrain untrusted paths in the caller."""
    source = Path(input_path)
    destination = Path(output_path)
    suffix = _normalize_suffix(destination.suffix if output_format is None else output_format)
    if suffix not in _SUPPORTED_OUTPUTS:
        raise UnsupportedFormatError(
            f"Unsupported output format {suffix or '(no extension)'!r}."
        )

    document = _load_document(source, resource_limits, input_format)
    warn_if_suspicious(document)
    if remove_hidden_characters:
        document = remove_suspicious_characters(document)
    template, colors = _resolve_template(preset, color_scheme, font_family)
    if suffix in {".md", ".cv"}:
        input_suffix = source.suffix.lower() if input_format is None else _normalize_suffix(input_format)
        rendered = _render_markdown(document, escape_markup=input_suffix not in {".md", ".cv"})
        destination.write_text(rendered, encoding="utf-8")
    elif suffix == ".html":
        rendered = render_document(document, suffix, template, colors)
        destination.write_text(rendered or "", encoding="utf-8")
    elif suffix == ".docx":
        _render_docx(document, template, colors, destination)
    else:
        _render_pdf(document, template, colors, destination)
    return destination


_TEXT_FORMATS = {".md", ".cv", ".txt", ".html", ".rst", ".tex"}


def _parse_text_input(text: str, suffix: str) -> Document:
    if suffix == ".html":
        return parse_html(text)
    if suffix == ".rst":
        return parse_rst(text)
    if suffix == ".tex":
        return parse_tex(text)
    return parse_markdown(text)


def _load_text_document_from_bytes(data: bytes, suffix: str) -> Document:
    if suffix == ".rtf":
        return _load_binary_document(BytesIO(data), suffix)
    return _parse_text_input(_decode_text_input(data, suffix), suffix)
