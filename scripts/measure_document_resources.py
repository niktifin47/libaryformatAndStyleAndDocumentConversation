"""Measure synthetic document conversion stages in a single Python process."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import platform
import statistics
import sys
import time
import tracemalloc
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Linux_MacOs_Windows support" / "src"))

from api_format_fix import format_content, parse_html, parse_markdown, render_document
from api_format_fix.renderer import (
    _load_binary_document,
    _render_docx,
    _render_pdf,
    _resolve_template,
)
from measure_pdf_resources import current_process_rss_bytes, peak_process_rss_bytes

PARAGRAPH = "Synthetic document text with numbers 12345 and a short list of ordinary words."
CASES = ("plain", "docx", "odt", "rtf", "html", "markdown", "outputs", "repeat")


def canonical_zip(data: bytes) -> bytes:
    output = BytesIO()
    with ZipFile(BytesIO(data)) as original, ZipFile(output, "w") as rewritten:
        for item in original.infolist():
            fixed = ZipInfo(item.filename, (1980, 1, 1, 0, 0, 0))
            fixed.compress_type = item.compress_type
            fixed.external_attr = item.external_attr
            rewritten.writestr(fixed, original.read(item))
    return output.getvalue()


def sample_text(size: str, *, plain: bool = False) -> str:
    count = (4 if size == "small" else 4096) if plain else (4 if size == "small" else 256)
    return "# Synthetic document\n\n" + "\n\n".join(
        f"{PARAGRAPH} Paragraph {index:04d}." for index in range(count)
    )


def odt_sample(text: str) -> bytes:
    from odf.opendocument import OpenDocumentText
    from odf.text import P

    document = OpenDocumentText()
    for line in text.split("\n\n"):
        paragraph = P()
        paragraph.addText(line)
        document.text.addElement(paragraph)
    output = BytesIO()
    document.save(output)
    return canonical_zip(output.getvalue())


def timed(operation, iterations: int) -> dict[str, object]:
    samples = []
    for _ in range(iterations):
        started = time.perf_counter()
        result = operation()
        samples.append(time.perf_counter() - started)
        if result is None:
            raise RuntimeError("Benchmark operation returned no result")
        del result
    return {
        "samples_seconds": samples,
        "median_seconds": statistics.median(samples),
    }


def measure(case: str, size: str, iterations: int) -> dict[str, object]:
    text = sample_text(size, plain=case == "plain")
    document = parse_markdown(text)
    template, colors = _resolve_template("formal", None)
    data = text.encode("utf-8")
    phases = {}
    retention = None

    if case == "plain":
        phases["conversion"] = timed(lambda: format_content(data, ".txt", ".html"), iterations)
    elif case == "docx":
        output = BytesIO()
        _render_docx(document, template, colors, output)
        data = canonical_zip(output.getvalue())
        phases["extraction"] = timed(
            lambda: _load_binary_document(BytesIO(data), ".docx"), iterations
        )
        extracted = _load_binary_document(BytesIO(data), ".docx")
        phases["html_rendering"] = timed(
            lambda: render_document(extracted, ".html"), iterations
        )
    elif case == "odt":
        data = odt_sample(text)
        phases["extraction"] = timed(
            lambda: _load_binary_document(BytesIO(data), ".odt"), iterations
        )
    elif case == "rtf":
        data = ("{\\rtf1\\ansi " + text.replace("\n\n", "\\par ") + "}").encode("ascii")
        phases["extraction"] = timed(
            lambda: _load_binary_document(BytesIO(data), ".rtf"), iterations
        )
    elif case == "html":
        html = "<html><body>" + "".join(
            f"<p>{line}</p>" for line in text.split("\n\n")
        ) + "</body></html>"
        data = html.encode("utf-8")
        phases["parsing"] = timed(lambda: parse_html(html), iterations)
    elif case == "markdown":
        phases["parsing"] = timed(lambda: parse_markdown(text), iterations)
    elif case == "outputs":
        for suffix in (".md", ".cv", ".html"):
            phases[suffix] = timed(
                lambda suffix=suffix: render_document(document, suffix), iterations
            )

        def render_binary(renderer):
            output = BytesIO()
            renderer(document, template, colors, output)
            return output.getvalue()

        phases[".docx"] = timed(lambda: render_binary(_render_docx), iterations)
        phases[".pdf"] = timed(lambda: render_binary(_render_pdf), iterations)
    else:
        retained = []
        resident = []
        samples = []
        rss_supported = sys.platform == "win32" or sys.platform.startswith("linux")
        if rss_supported:
            current_process_rss_bytes()
        tracemalloc.start()
        for _ in range(iterations):
            started = time.perf_counter()
            result = format_content(data, ".txt", ".html")
            samples.append(time.perf_counter() - started)
            del result
            gc.collect()
            if rss_supported:
                resident.append(current_process_rss_bytes())
            snapshot = tracemalloc.take_snapshot().filter_traces(
                (
                    tracemalloc.Filter(False, __file__),
                    tracemalloc.Filter(False, tracemalloc.__file__),
                    tracemalloc.Filter(False, current_process_rss_bytes.__code__.co_filename),
                )
            )
            retained.append(sum(stat.size for stat in snapshot.statistics("filename")))
            del snapshot
        tracemalloc.stop()
        phases["conversion"] = {
            "samples_seconds": samples,
            "median_seconds": statistics.median(samples),
        }
        retention = {
            "traced_python_bytes_after_gc": retained,
            "process_rss_bytes_after_gc": resident if rss_supported else None,
        }

    return {
        "case": case,
        "size": size,
        "iterations": iterations,
        "input_bytes": len(data),
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "phases": phases,
        "peak_process_rss_bytes": peak_process_rss_bytes(),
        "retention": retention,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, choices=CASES)
    parser.add_argument("--size", choices=("small", "large"), default="small")
    parser.add_argument("--iterations", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 20:
        parser.error("--iterations must be between 1 and 20")
    print(json.dumps(measure(args.case, args.size, args.iterations), sort_keys=True))


if __name__ == "__main__":
    main()
