import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "measure_document_resources.py"


def run_benchmark(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize(
    ("case", "dependency", "phases"),
    [
        ("plain", None, {"conversion"}),
        ("docx", "docx", {"extraction", "html_rendering"}),
        ("odt", "odf", {"extraction"}),
        ("rtf", "striprtf", {"extraction"}),
        ("html", None, {"parsing"}),
        ("markdown", None, {"parsing"}),
        ("outputs", "docx", {".md", ".cv", ".html", ".docx", ".pdf"}),
        ("repeat", None, {"conversion"}),
    ],
)
def test_synthetic_benchmark_cases(case, dependency, phases):
    if dependency:
        pytest.importorskip(dependency)
    if case == "outputs":
        pytest.importorskip("reportlab")
    args = ("--case", case, "--iterations", "2")
    first = run_benchmark(*args)
    second = run_benchmark(*args)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    measurement = json.loads(first.stdout)
    assert measurement["input_sha256"] == json.loads(second.stdout)["input_sha256"]
    assert measurement["input_bytes"] > 0
    assert measurement["peak_process_rss_bytes"] > 0
    assert set(measurement["phases"]) == phases
    assert all(len(value["samples_seconds"]) == 2 for value in measurement["phases"].values())
    if case == "repeat":
        assert len(measurement["retention"]["traced_python_bytes_after_gc"]) == 2
        rss = measurement["retention"]["process_rss_bytes_after_gc"]
        if sys.platform == "win32" or sys.platform.startswith("linux"):
            assert len(rss) == 2
            assert all(value > 0 for value in rss)
        else:
            assert rss is None


@pytest.mark.parametrize("iterations", ["0", "21"])
def test_benchmark_rejects_unbounded_iteration_counts(iterations):
    result = run_benchmark("--case", "plain", "--iterations", iterations)
    assert result.returncode != 0
    assert "--iterations must be between 1 and 20" in result.stderr


@pytest.mark.parametrize("iterations", ["1", "20"])
def test_benchmark_accepts_bounded_iteration_limits(iterations):
    result = run_benchmark("--case", "plain", "--iterations", iterations)
    assert result.returncode == 0, result.stderr
    measurement = json.loads(result.stdout)
    assert len(measurement["phases"]["conversion"]["samples_seconds"]) == int(iterations)


def test_benchmark_rejects_non_integer_iteration_counts():
    result = run_benchmark("--case", "plain", "--iterations", "not-an-integer")
    assert result.returncode != 0
    assert "invalid int value" in result.stderr
