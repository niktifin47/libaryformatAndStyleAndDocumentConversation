"""Compare configured PDF limits with observed parser activity."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import tracemalloc
from importlib import import_module
from pathlib import Path
from typing import Any

from measure_pdf_resources import peak_process_rss_bytes, synthetic_pdf

SCRIPT = Path(__file__).resolve()


def measure_worker(page_count: int, chars_per_page: int, scenario: str, limit: int | None) -> dict[str, Any]:
    from api_format_fix import ResourceLimitError, ResourceLimits, format_content

    pypdf = import_module("pypdf")
    PageObject = import_module("pypdf._page").PageObject

    data = synthetic_pdf(page_count, chars_per_page)
    original_reader = pypdf.PdfReader
    original_extract_text = PageObject.extract_text
    parser_opens = 0
    page_extract_calls = 0
    extracted_page_characters = 0

    def tracked_reader(*args: Any, **kwargs: Any) -> Any:
        nonlocal parser_opens
        parser_opens += 1
        return original_reader(*args, **kwargs)

    def tracked_extract_text(page: Any, *args: Any, **kwargs: Any) -> str:
        nonlocal page_extract_calls, extracted_page_characters
        page_extract_calls += 1
        text = original_extract_text(page, *args, **kwargs)
        extracted_page_characters += len(text)
        return text

    pypdf.PdfReader = tracked_reader
    PageObject.extract_text = tracked_extract_text

    limits = ResourceLimits()
    if scenario == "input":
        limits = ResourceLimits(max_input_bytes=limit)
    elif scenario == "pages":
        limits = ResourceLimits(max_pdf_pages=limit)
    elif scenario == "text":
        limits = ResourceLimits(max_text_chars=limit)
    elif scenario != "unlimited":
        raise ValueError(f"Unknown scenario: {scenario}")

    tracemalloc.start()
    started = time.perf_counter()
    error_type = None
    error_message = None
    output_characters = 0
    try:
        output = format_content(data, ".pdf", ".md", resource_limits=limits)
        output_characters = len(output)
    except ResourceLimitError as error:
        error_type = type(error).__name__
        error_message = str(error)
    elapsed = time.perf_counter() - started
    _, peak_traced_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "scenario": scenario,
        "configured_limit": limit,
        "input_bytes": len(data),
        "page_count": page_count,
        "chars_per_page": chars_per_page,
        "outcome": "accepted" if error_type is None else "rejected",
        "error_type": error_type,
        "error_message": error_message,
        "parser_opens": parser_opens,
        "page_extract_calls": page_extract_calls,
        "extracted_page_characters": extracted_page_characters,
        "output_characters": output_characters,
        "elapsed_seconds": round(elapsed, 6),
        "peak_traced_python_bytes": peak_traced_bytes,
        "peak_process_rss_bytes": peak_process_rss_bytes(),
    }


def run_worker(
    page_count: int,
    chars_per_page: int,
    scenario: str,
    limit: int | None = None,
) -> dict[str, Any]:
    command = [
        sys.executable,
        str(SCRIPT),
        "--worker",
        scenario,
        "--pages",
        str(page_count),
        "--chars-per-page",
        str(chars_per_page),
    ]
    if limit is not None:
        command.extend(["--configured-limit", str(limit)])
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def compare_limits(page_count: int, chars_per_page: int) -> dict[str, Any]:
    baseline = run_worker(page_count, chars_per_page, "unlimited")
    raw_text_characters = baseline["extracted_page_characters"]
    scenarios = [
        ("input_at_limit", "input", baseline["input_bytes"]),
        ("input_over_limit", "input", baseline["input_bytes"] - 1),
        ("pages_at_limit", "pages", page_count),
        ("pages_over_limit", "pages", page_count - 1),
        ("text_at_limit", "text", raw_text_characters),
        ("text_over_limit", "text", raw_text_characters - 1),
    ]
    observations = []
    for name, scenario, limit in scenarios:
        observation = run_worker(page_count, chars_per_page, scenario, limit)
        observation["comparison"] = name
        observations.append(observation)
    return {
        "baseline": baseline,
        "observations": observations,
    }


def positive_integer(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--worker",
        choices=("unlimited", "input", "pages", "text"),
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--pages", type=positive_integer, default=10)
    parser.add_argument("--chars-per-page", type=positive_integer, default=256)
    parser.add_argument("--configured-limit", type=positive_integer)
    args = parser.parse_args()

    if args.worker is not None:
        if args.worker != "unlimited" and args.configured_limit is None:
            parser.error("--configured-limit is required for constrained workers")
        print(
            json.dumps(
                measure_worker(
                    args.pages,
                    args.chars_per_page,
                    args.worker,
                    args.configured_limit,
                ),
                sort_keys=True,
            )
        )
        return 0

    print(json.dumps(compare_limits(args.pages, args.chars_per_page), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
