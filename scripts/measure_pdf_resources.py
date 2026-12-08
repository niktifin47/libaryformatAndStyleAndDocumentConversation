"""Measure Python heap and elapsed time while extracting a PDF's text."""

from __future__ import annotations

import argparse
import random
import sys
import time
import tracemalloc
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Linux_MacOs_Windows support" / "src"))

from api_format_fix import format_content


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
    pdf = Canvas(output, pageCompression=1)
    for _ in range(page_count):
        pdf.drawString(36, 720, text)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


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
    args = parser.parse_args()
    if args.pages <= 0 or args.chars_per_page <= 0:
        parser.error("--pages and --chars-per-page must be positive")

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
