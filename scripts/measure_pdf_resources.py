"""Measure Python heap and elapsed time while extracting a PDF's text."""

from __future__ import annotations

import argparse
import binascii
import ctypes
import hashlib
import json
import os
import random
import struct
import sys
import time
import tracemalloc
import zlib
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Linux_MacOs_Windows support" / "src"))

from api_format_fix import ResourceLimits, format_content


def synthetic_pdf(page_count: int, chars_per_page: int) -> bytes:
    try:
        from reportlab.pdfgen.canvas import Canvas
    except ImportError as error:
        raise SystemExit(
            "Generating the synthetic sample requires the PDF extra: pip install LFSDC[pdf]."
        ) from error

    generator = random.Random(510)
    alphabet = "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789"
    text = "".join(generator.choice(alphabet) for _ in range(chars_per_page))
    output = BytesIO()
    pdf = Canvas(output, pageCompression=1, invariant=1)
    for _ in range(page_count):
        pdf.drawString(36, 720, text)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def synthetic_object_graph_pdf(node_count: int) -> bytes:
    try:
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject, NameObject, NumberObject
    except ImportError as error:
        raise SystemExit(
            "Generating the object-graph sample requires the PDF extra: pip install LFSDC[pdf]."
        ) from error

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    next_node = None
    for node_index in range(node_count - 1, -1, -1):
        node = DictionaryObject({NameObject("/Value"): NumberObject(node_index)})
        if next_node is not None:
            node[NameObject("/Next")] = next_node
        next_node = writer._add_object(node)
    if next_node is not None:
        writer._root_object[NameObject("/BenchmarkGraph")] = next_node

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def synthetic_compressed_stream_pdf(page_count: int) -> bytes:
    try:
        from reportlab.pdfgen.canvas import Canvas
    except ImportError as error:
        raise SystemExit(
            "Generating the compressed-stream sample requires the PDF extra: "
            "pip install LFSDC[pdf]."
        ) from error

    output = BytesIO()
    pdf = Canvas(output, pageCompression=1, invariant=1)
    line = "API Format Fix synthetic compressed stream " * 4
    for _ in range(page_count):
        for line_index in range(100):
            pdf.drawString(36, 740 - line_index * 7, f"{line}{line_index:03d}")
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    checksum = binascii.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)


def _synthetic_png(image_index: int, width: int = 128, height: int = 128) -> bytes:
    generator = random.Random(510 + image_index)
    rows = b"".join(
        b"\x00" + generator.randbytes(width * 3)
        for _ in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(rows, level=9))
        + _png_chunk(b"IEND", b"")
    )


def synthetic_image_pdf(image_count: int) -> bytes:
    try:
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen.canvas import Canvas
    except ImportError as error:
        raise SystemExit(
            "Generating the image-heavy sample requires the PDF extra: "
            "pip install LFSDC[pdf]."
        ) from error

    output = BytesIO()
    pdf = Canvas(output, pageCompression=1, invariant=1)
    for image_index in range(image_count):
        position = image_index % 4
        if position == 0 and image_index:
            pdf.showPage()
        x = 36 + (position % 2) * 260
        y = 36 + (position // 2) * 300
        image = ImageReader(BytesIO(_synthetic_png(image_index)))
        pdf.drawImage(image, x, y, width=220, height=220)
    pdf.save()
    return output.getvalue()


def inspect_pdf_streams(data: bytes) -> dict[str, int]:
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject

    reader = PdfReader(BytesIO(data))
    compressed_streams = 0
    compressed_stream_bytes = 0
    decoded_stream_bytes = 0
    image_xobjects = 0
    decoded_image_bytes = 0
    for page in reader.pages:
        contents = page.get("/Contents")
        if contents is not None:
            streams = contents if isinstance(contents, ArrayObject) else [contents]
            for stream_reference in streams:
                stream = stream_reference.get_object()
                filters = stream.get("/Filter")
                filter_names = (
                    [str(value) for value in filters]
                    if isinstance(filters, ArrayObject)
                    else [str(filters)]
                )
                if "/FlateDecode" in filter_names:
                    compressed_streams += 1
                    compressed_stream_bytes += len(stream._data)
                    decoded_stream_bytes += len(stream.get_data())

        resources = page.get("/Resources")
        if resources is None:
            continue
        xobjects = resources.get_object().get("/XObject")
        if xobjects is None:
            continue
        for reference in xobjects.get_object().values():
            image = reference.get_object()
            if image.get("/Subtype") == "/Image":
                image_xobjects += 1
                decoded_image_bytes += len(image.get_data())

    return {
        "page_count": len(reader.pages),
        "compressed_stream_count": compressed_streams,
        "compressed_stream_bytes": compressed_stream_bytes,
        "decoded_stream_bytes": decoded_stream_bytes,
        "image_xobject_count": image_xobjects,
        "decoded_image_bytes": decoded_image_bytes,
    }


def measure_sample(data: bytes, sample: str, **details: int) -> dict[str, int | float | str]:
    tracemalloc.start()
    structure = inspect_pdf_streams(data)
    started = time.perf_counter()
    extracted = format_content(data, ".pdf", ".md")
    extraction_elapsed = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "sample": sample,
        **details,
        **structure,
        "input_bytes": len(data),
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "extracted_characters": len(extracted),
        "extraction_seconds": round(extraction_elapsed, 6),
        "peak_traced_python_bytes": peak_bytes,
        "peak_process_rss_bytes": peak_process_rss_bytes(),
    }


def measure_object_graph(node_count: int) -> dict[str, int | float | str]:
    from pypdf import PdfReader

    data = synthetic_object_graph_pdf(node_count)
    tracemalloc.start()
    reader = PdfReader(BytesIO(data))
    node = reader.trailer["/Root"]["/BenchmarkGraph"]
    started = time.perf_counter()
    resolved_nodes = 0
    checksum = 0
    while node is not None:
        resolved = node.get_object()
        checksum += int(resolved["/Value"])
        resolved_nodes += 1
        node = resolved.get("/Next")
    graph_elapsed = time.perf_counter() - started

    started = time.perf_counter()
    extracted = format_content(
        data,
        ".pdf",
        ".md",
        resource_limits=ResourceLimits(max_pdf_pages=1),
    )
    extraction_elapsed = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "input_bytes": len(data),
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "object_graph_nodes": resolved_nodes,
        "object_graph_checksum": checksum,
        "object_graph_resolution_seconds": round(graph_elapsed, 6),
        "extracted_characters": len(extracted),
        "extraction_seconds": round(extraction_elapsed, 6),
        "peak_traced_python_bytes": peak_bytes,
        "peak_process_rss_bytes": peak_process_rss_bytes(),
    }


def _windows_working_set_bytes() -> tuple[int, int]:
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    get_process_memory_info = psapi.GetProcessMemoryInfo
    get_process_memory_info.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(ProcessMemoryCounters),
        wintypes.DWORD,
    )
    get_process_memory_info.restype = wintypes.BOOL

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not get_process_memory_info(
        kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(counters.WorkingSetSize), int(counters.PeakWorkingSetSize)


def current_process_rss_bytes() -> int:
    if sys.platform == "win32":
        return _windows_working_set_bytes()[0]
    if sys.platform.startswith("linux"):
        resident_pages = int(Path("/proc/self/statm").read_text().split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE")
    raise NotImplementedError("Current process RSS is only supported on Windows and Linux.")


def peak_process_rss_bytes() -> int:
    if sys.platform == "win32":
        return _windows_working_set_bytes()[1]

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path, help="PDF to measure; defaults to a synthetic sample")
    parser.add_argument("--pages", type=int, default=100, help="synthetic sample page count")
    parser.add_argument(
        "--chars-per-page",
        type=int,
        default=2048,
        help="synthetic sample text characters per page",
    )
    parser.add_argument(
        "--object-graph-nodes",
        type=int,
        help="generate and resolve a synthetic indirect-object chain instead of text pages",
    )
    sample_group = parser.add_mutually_exclusive_group()
    sample_group.add_argument(
        "--compressed-stream-pages",
        type=int,
        help="generate a PDF with compressed page content streams",
    )
    sample_group.add_argument(
        "--image-count",
        type=int,
        help="generate a PDF with distinct synthetic PNG image XObjects",
    )
    args = parser.parse_args()
    if args.pages <= 0 or args.chars_per_page <= 0:
        parser.error("--pages and --chars-per-page must be positive")
    if args.object_graph_nodes is not None:
        if not 1 <= args.object_graph_nodes <= 10000:
            parser.error("--object-graph-nodes must be between 1 and 10000")
        print(json.dumps(measure_object_graph(args.object_graph_nodes), sort_keys=True))
        return 0
    if args.compressed_stream_pages is not None:
        if not 1 <= args.compressed_stream_pages <= 100:
            parser.error("--compressed-stream-pages must be between 1 and 100")
        data = synthetic_compressed_stream_pdf(args.compressed_stream_pages)
        result = measure_sample(
            data,
            "compressed_stream",
            requested_pages=args.compressed_stream_pages,
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    if args.image_count is not None:
        if not 1 <= args.image_count <= 32:
            parser.error("--image-count must be between 1 and 32")
        data = synthetic_image_pdf(args.image_count)
        result = measure_sample(data, "image_heavy", requested_images=args.image_count)
        print(json.dumps(result, sort_keys=True))
        return 0

    data = args.pdf.read_bytes() if args.pdf else synthetic_pdf(args.pages, args.chars_per_page)
    tracemalloc.start()
    started = time.perf_counter()
    text = format_content(data, ".pdf", ".md")
    elapsed = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(f"input_bytes={len(data)}")
    print(f"extracted_characters={len(text)}")
    print(f"elapsed_seconds={elapsed:.3f}")
    print(f"peak_traced_python_bytes={peak_bytes}")
    print(f"peak_process_rss_bytes={peak_process_rss_bytes()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
