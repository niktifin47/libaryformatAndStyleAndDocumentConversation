import json
import subprocess
import sys
from pathlib import Path
from runpy import run_path

import pytest


def test_synthetic_pdf_is_byte_for_byte_reproducible():
    pytest.importorskip("reportlab")
    repository_root = Path(__file__).resolve().parents[2]
    benchmark = run_path(str(repository_root / "scripts" / "measure_pdf_resources.py"))
    synthetic_pdf = benchmark["synthetic_pdf"]

    assert synthetic_pdf(2, 32) == synthetic_pdf(2, 32)


def test_synthetic_object_graph_pdf_is_byte_for_byte_reproducible():
    pytest.importorskip("pypdf")
    repository_root = Path(__file__).resolve().parents[2]
    benchmark = run_path(str(repository_root / "scripts" / "measure_pdf_resources.py"))

    assert benchmark["synthetic_object_graph_pdf"](32) == benchmark[
        "synthetic_object_graph_pdf"
    ](32)


def test_peak_process_rss_is_reported_in_bytes():
    repository_root = Path(__file__).resolve().parents[2]
    benchmark = run_path(str(repository_root / "scripts" / "measure_pdf_resources.py"))

    assert benchmark["peak_process_rss_bytes"]() > 0


def test_oversized_pdf_page_count_is_rejected_in_isolated_process():
    pytest.importorskip("reportlab")
    repository_root = Path(__file__).resolve().parents[2]
    script = repository_root / "scripts" / "measure_pdf_resources.py"
    code = """
import runpy
import sys

benchmark = runpy.run_path(sys.argv[1])
from api_format_fix import ResourceLimitError, ResourceLimits, format_content

data = benchmark["synthetic_pdf"](1000, 1)
try:
    format_content(data, ".pdf", ".md", resource_limits=ResourceLimits(max_pdf_pages=999))
except ResourceLimitError as error:
    print(error)
else:
    raise SystemExit("page limit was not enforced")
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(script)],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    assert "PDF contains 1000 pages" in result.stdout


def test_indirect_object_graph_is_resolved_in_isolated_process():
    pytest.importorskip("pypdf")
    repository_root = Path(__file__).resolve().parents[2]
    script = repository_root / "scripts" / "measure_pdf_resources.py"
    result = subprocess.run(
        [sys.executable, str(script), "--object-graph-nodes", "10000"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    measurement = json.loads(result.stdout)

    assert measurement["object_graph_nodes"] == 10000
    assert measurement["object_graph_checksum"] == sum(range(10000))
    assert measurement["extracted_characters"] == 0
    assert measurement["peak_process_rss_bytes"] > 0


@pytest.mark.parametrize(
    ("option", "value", "sample_name"),
    [
        ("--compressed-stream-pages", "2", "compressed_stream"),
        ("--image-count", "4", "image_heavy"),
    ],
)
def test_compressed_and_image_pdf_samples_run_in_isolated_process(
    option: str, value: str, sample_name: str
):
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdf")
    repository_root = Path(__file__).resolve().parents[2]
    script = repository_root / "scripts" / "measure_pdf_resources.py"
    result = subprocess.run(
        [sys.executable, str(script), option, value],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    measurement = json.loads(result.stdout)
    repeat_result = subprocess.run(
        [sys.executable, str(script), option, value],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    repeat_measurement = json.loads(repeat_result.stdout)

    assert measurement["sample"] == sample_name
    assert measurement["input_bytes"] > 0
    assert measurement["input_sha256"] == repeat_measurement["input_sha256"]
    assert measurement["peak_process_rss_bytes"] > 0
    expected_units = int(value)
    if sample_name == "compressed_stream":
        assert measurement["compressed_stream_count"] >= expected_units
        assert measurement["decoded_stream_bytes"] > measurement["compressed_stream_bytes"]
    else:
        assert measurement["image_xobject_count"] == expected_units
        assert measurement["decoded_image_bytes"] >= expected_units * 128 * 128 * 3


def test_image_sample_size_is_bounded():
    repository_root = Path(__file__).resolve().parents[2]
    script = repository_root / "scripts" / "measure_pdf_resources.py"
    result = subprocess.run(
        [sys.executable, str(script), "--image-count", "33"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )

    assert result.returncode == 2
    assert "--image-count must be between 1 and 32" in result.stderr


def test_pdf_constraint_probe_records_timeout_and_memory_limit_outcomes():
    repository_root = Path(__file__).resolve().parents[2]
    script = repository_root / "scripts" / "probe_pdf_constraints.py"
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    probe = json.loads(result.stdout)

    assert probe["timeout"]["outcome"] == "timeout_terminated_worker"
    assert probe["timeout"]["configured_timeout_seconds"] == 0.05
    assert probe["memory"]["memory_limit_mib"] == 192
    assert probe["memory"]["allocation_mib"] == 384
    if probe["memory"]["outcome"] == "memory_limit_setup_failed":
        assert sys.platform == "darwin"
        assert "RLIMIT_AS is unavailable" in probe["memory"]["error"]
    else:
        assert probe["memory"]["outcome"] in {
            "memory_limit_rejected_allocation",
            "memory_limited_worker_terminated",
        }


def test_pdf_limit_comparison_observes_enforcement_stages():
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdf")
    repository_root = Path(__file__).resolve().parents[2]
    script = repository_root / "scripts" / "compare_pdf_limits.py"
    result = subprocess.run(
        [sys.executable, str(script), "--pages", "2", "--chars-per-page", "32"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    comparison = json.loads(result.stdout)
    observations = {
        item["comparison"]: item for item in comparison["observations"]
    }

    assert comparison["baseline"]["parser_opens"] == 1
    assert comparison["baseline"]["page_extract_calls"] == 2
    assert observations["input_at_limit"]["outcome"] == "accepted"
    assert observations["input_over_limit"]["parser_opens"] == 0
    assert observations["pages_at_limit"]["page_extract_calls"] == 2
    assert observations["pages_over_limit"]["parser_opens"] == 1
    assert observations["pages_over_limit"]["page_extract_calls"] == 0
    assert observations["text_at_limit"]["outcome"] == "accepted"
    assert observations["text_over_limit"]["outcome"] == "rejected"
    assert observations["text_over_limit"]["page_extract_calls"] == 2
