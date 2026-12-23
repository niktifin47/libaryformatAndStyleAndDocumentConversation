import json
import os
import subprocess
import sys

import pytest

from api_format_fix import cli


def _run_cli(*args: str, data: bytes = b"") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "api_format_fix.cli", *args],
        input=data, capture_output=True, check=False, timeout=20,
    )


def test_cli_prints_package_version(monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setattr(sys, "argv", ["api-format-fix", "--version"])

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 0
    assert capsys.readouterr().out == f"api-format-fix {cli.__version__}\n"


@pytest.mark.parametrize("available", [False, True])
def test_cli_diagnostics_are_json_and_describe_formats_and_dependencies(
    monkeypatch: pytest.MonkeyPatch, capsys, available: bool,
):
    monkeypatch.setattr(sys, "argv", ["api-format-fix", "--diagnostics"])
    monkeypatch.setattr(cli.importlib.util, "find_spec", lambda name: object() if available else None)

    cli.main()

    diagnostics = json.loads(capsys.readouterr().out)
    assert diagnostics["version"] == cli.__version__
    assert diagnostics["python"]
    assert diagnostics["platform"]
    assert diagnostics["formats"][".rtf"] == {"read": True, "write": False}
    assert diagnostics["formats"][".pdf"] == {"read": True, "write": True}
    assert diagnostics["optional_dependencies"] == {
        "docx": {"docx": available},
        "odt": {"odf": available},
        "pdf": {"pypdf": available, "reportlab": available},
        "rtf": {"striprtf": available},
    }


def test_cli_reports_format_errors_concisely(monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setattr(sys, "argv", ["api-format-fix", "input.md", "output.doc"])

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert "Unsupported output format" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("input_path", "message"),
    [
        ("input.xyz", "Unsupported input format '.xyz'."),
        ("input", "Unsupported input format '(no extension)'."),
    ],
)
def test_cli_reports_unsupported_input_formats(
    monkeypatch: pytest.MonkeyPatch, capsys, input_path: str, message: str
):
    monkeypatch.setattr(sys, "argv", ["api-format-fix", input_path, "output.md"])

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert message in capsys.readouterr().err


def test_cli_prompts_before_removing_hidden_characters(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    source = tmp_path / "input.md"
    destination = tmp_path / "output.md"
    source.write_text("Visible\u2066hidden\u2069", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["api-format-fix", str(source), str(destination)])
    monkeypatch.setattr(sys, "stdin", type("Terminal", (), {"isatty": lambda self: True})())
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")

    with pytest.warns(UserWarning, match=r"2 suspicious invisible/control character"):
        cli.main()

    assert destination.read_text(encoding="utf-8") == "Visiblehidden\n"


@pytest.mark.parametrize("json_errors", [False, True])
def test_cli_exits_with_130_when_the_prompt_is_cancelled(
    monkeypatch: pytest.MonkeyPatch, capsys, json_errors,
):
    args = ["api-format-fix", "input.md", "output.md"]
    monkeypatch.setattr(sys, "argv", [*args, "--json-errors"] if json_errors else args)
    monkeypatch.setattr(sys, "stdin", type("Terminal", (), {"isatty": lambda self: True})())
    monkeypatch.setattr(cli, "inspect_file", lambda path, **kwargs: ("finding",))

    def cancel_prompt(prompt: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", cancel_prompt)

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 130
    captured = capsys.readouterr()
    assert captured.out == ""
    if json_errors:
        assert json.loads(captured.err) == {
            "error": {"kind": "cancelled", "message": "Cancelled.", "exitCode": 130},
        }
    else:
        assert captured.err == "\nCancelled.\n"


def test_cli_reports_malformed_pdf_concisely(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys
):
    source = tmp_path / "input.pdf"
    source.write_bytes(b"not a PDF")
    monkeypatch.setattr(sys, "argv", ["api-format-fix", str(source), str(tmp_path / "output.md")])

    with pytest.raises(SystemExit) as error:
        cli.main()

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "Could not read PDF document" in output
    assert str(source) in output
    assert "invalid pdf header" not in output
    assert "EOF marker not found" not in output
    assert "Traceback" not in output


def test_cli_reports_malformed_docx_concisely(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys
):
    source = tmp_path / "input.docx"
    source.write_bytes(b"not a DOCX")
    monkeypatch.setattr(sys, "argv", ["api-format-fix", str(source), str(tmp_path / "output.md")])

    with pytest.raises(SystemExit) as error:
        cli.main()

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "Could not read DOCX document" in output
    assert "Traceback" not in output


def test_cli_reports_encrypted_pdf_concisely(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys
):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("secret")
    source = tmp_path / "encrypted.pdf"
    with source.open("wb") as target:
        writer.write(target)
    monkeypatch.setattr(
        sys,
        "argv",
        ["api-format-fix", str(source), str(tmp_path / "output.md")],
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "encrypted PDFs are not supported" in output
    assert str(source) in output
    assert "Traceback" not in output


def test_cli_enforces_explicit_input_limit_concisely(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys
):
    source = tmp_path / "input.md"
    source.write_text("Resume", encoding="utf-8")
    destination = tmp_path / "output.md"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "api-format-fix",
            "--max-input-bytes",
            "4",
            str(source),
            str(destination),
        ],
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "max_input_bytes" in output
    assert "Traceback" not in output
    assert not destination.exists()


def test_cli_accepts_decompressed_xml_limit(monkeypatch: pytest.MonkeyPatch, capsys):
    from api_format_fix import ResourceLimitError

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "api-format-fix",
            "--max-decompressed-bytes",
            "128",
            "--max-total-decompressed-bytes",
            "1024",
            "input.docx",
            "output.md",
        ],
    )
    monkeypatch.setattr(cli, "inspect_file", lambda path, **kwargs: ())

    def fail_formatting(*args, **kwargs):
        assert kwargs["resource_limits"].max_decompressed_bytes == 128
        assert kwargs["resource_limits"].max_total_decompressed_bytes == 1024
        raise ResourceLimitError("max_decompressed_bytes")

    monkeypatch.setattr(cli, "format_file", fail_formatting)

    with pytest.raises(SystemExit) as error:
        cli.main()

    output = capsys.readouterr().err
    assert error.value.code == 2
    assert "max_decompressed_bytes" in output


def test_cli_debug_prints_traceback(monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["api-format-fix", "--debug", "input.md", "output.html"],
    )

    def fail_formatting(*args, **kwargs):
        raise ValueError("Invalid input details")

    monkeypatch.setattr(cli, "inspect_file", lambda path, **kwargs: ())
    monkeypatch.setattr(cli, "format_file", fail_formatting)
    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 1
    output = capsys.readouterr().err
    assert "Traceback (most recent call last)" in output
    assert "Invalid input details" in output


def test_json_errors_preserve_usage_conversion_and_debug_status(tmp_path):
    usage = _run_cli("--unknown", "--json-errors")
    assert usage.returncode == 2
    assert usage.stdout == b""
    error = json.loads(usage.stderr)["error"]
    assert error.keys() == {"kind", "message", "exitCode"}
    assert error["kind"] == "usage"
    assert error["exitCode"] == 2
    assert "--unknown" in error["message"]

    paths = str(tmp_path / "missing.md"), str(tmp_path / "out.md")
    failure = _run_cli("--json-errors", *paths)
    assert failure.returncode == 2
    assert json.loads(failure.stderr)["error"]["kind"] == "conversion"
    debug = _run_cli("--json-errors", "--debug", *paths)
    assert debug.returncode == 1
    detail = json.loads(debug.stderr)["error"]
    assert detail["exitCode"] == 1
    assert "FileNotFoundError" in detail["stack"]


def test_stdio_carries_only_document_bytes_and_enforces_input_limit():
    args = ("--input-format", "MD", "--output-format", ".docx", "-", "-")
    source = "# R\u00e9sum\u00e9".encode("utf-8")
    binary = _run_cli(*args, data=source)
    assert binary.returncode == 0, binary.stderr
    assert binary.stdout.startswith(b"PK")
    round_trip = _run_cli(
        "--input-format=docx", "--output-format=md", "-", "-", data=binary.stdout
    )
    assert round_trip.returncode == 0, round_trip.stderr
    assert round_trip.stdout == source + b"\n"

    limited = _run_cli("--max-input-bytes", "7", *args, data=source)
    assert limited.returncode == 2
    assert b"max_input_bytes" in limited.stderr
    assert limited.stdout == b""
    assert b"--input-format is required" in _run_cli("-", "out.md").stderr
    assert b"--output-format is required" in _run_cli("input.md", "-").stderr


def test_format_overrides_replace_both_path_extensions(tmp_path):
    folder = tmp_path / "caf\u00e9 docs"
    folder.mkdir()
    source, output = folder / "entr\u00e9e.md", folder / "r\u00e9sultat.txt"
    source.write_text("<h1>Visible</h1>", encoding="utf-8")
    result = _run_cli(str(source), "--input-format", "HTML", str(output), "--output-format", "md")
    assert result.returncode == 0, result.stderr
    assert output.read_text(encoding="utf-8") == "# Visible\n"
    assert _run_cli(str(source), str(output), "--output-format", "txt").returncode == 2


def test_batch_preflights_name_collisions_and_existing_destinations(tmp_path):
    first, second, collision = (tmp_path / name for name in ("first.md", "second.md", "FIRST.txt"))
    first_output, second_output = tmp_path / "first.html", tmp_path / "second.html"
    first.write_text("# First", encoding="utf-8")
    second.write_text("# Second", encoding="utf-8")
    collision.write_text("# Collision", encoding="utf-8")
    args = ("--output-dir", str(tmp_path), "--output-format", "html", str(first))
    conflict = _run_cli(*args, str(collision))
    assert conflict.returncode == 2
    assert b"Batch output name collision" in conflict.stderr
    assert not list(tmp_path.glob("*.html"))
    second_output.write_text("sentinel", encoding="utf-8")
    existing = _run_cli(*args, str(second))
    assert existing.returncode == 2
    assert b"Batch output already exists" in existing.stderr
    assert not first_output.exists()
    assert second_output.read_text(encoding="utf-8") == "sentinel"
    second_output.unlink()

    result = _run_cli(*args, str(second))
    assert result.returncode == 0, result.stderr
    assert "First" in first_output.read_text(encoding="utf-8")
    assert "Second" in second_output.read_text(encoding="utf-8")


def test_batch_keeps_completed_output_and_stops_before_later_inputs(tmp_path):
    first, missing, last = (tmp_path / name for name in ("first.md", "missing.md", "last.md"))
    first.write_text("# First", encoding="utf-8")
    last.write_text("# Last", encoding="utf-8")
    result = _run_cli(
        "--output-dir", str(tmp_path), "--output-format", "html", "--json-errors",
        str(first), str(missing), str(last),
    )
    assert result.returncode == 2
    error = json.loads(result.stderr)["error"]
    assert (error["kind"], error["exitCode"]) == ("conversion", 2)
    assert missing.name in error["message"]
    assert sorted(path.name for path in tmp_path.glob("*.html")) == ["first.html"]
    assert "<h1>First</h1>" in (tmp_path / "first.html").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="chmod does not set Windows directory ACLs")
def test_batch_reports_denied_output_directory(tmp_path):
    source = tmp_path / "input.md"
    source.write_text("# Input", encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    output.chmod(0o500)
    try:
        if os.access(output, os.W_OK):
            pytest.skip("Current user can write despite directory mode")
        result = _run_cli(
            "--output-dir", str(output), "--output-format", "html", "--json-errors", str(source),
        )
        assert result.returncode == 2
        assert result.stdout == b""
        error = json.loads(result.stderr)["error"]
        assert (error["kind"], error["exitCode"]) == ("conversion", 2)
        assert "Permission denied" in error["message"]
        assert not list(output.iterdir())
    finally:
        output.chmod(0o700)


def test_docx_stream_rejects_empty_and_truncated_input_and_keeps_warnings_off_stdout():
    binary = _run_cli(
        "-", "-", "--input-format", "md", "--output-format", "docx",
        "--remove-hidden-characters", data="Visible\u2066hidden\u2069".encode(),
    )
    assert binary.returncode == 0, binary.stderr
    assert binary.stdout.startswith(b"PK\x03\x04")
    assert b"suspicious invisible/control character" in binary.stderr

    args = ("-", "-", "--input-format", "docx", "--output-format", "md", "--json-errors")
    round_trip = _run_cli(*args, data=binary.stdout)
    assert round_trip.returncode == 0, round_trip.stderr
    assert round_trip.stdout == b"Visiblehidden\n"
    for data in (b"", binary.stdout[: len(binary.stdout) // 2]):
        invalid = _run_cli(*args, data=data)
        assert invalid.returncode == 2
        assert invalid.stdout == b""
        error = json.loads(invalid.stderr)["error"]
        assert (error["kind"], error["exitCode"]) == ("conversion", 2)
        assert "Could not read DOCX" in error["message"]


def test_closed_stdout_pipe_exits_nonzero():
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as stdout:
        result = subprocess.run(
            [sys.executable, "-m", "api_format_fix.cli", "-", "-",
             "--input-format", "md", "--output-format", "md", "--json-errors"],
            input=b"document text\n" * 8192, stdout=stdout, stderr=subprocess.PIPE,
            check=False, timeout=20,
        )
    assert result.returncode > 0
    expected = (b"Broken pipe", b"[Errno 22] Invalid argument") if sys.platform == "win32" else (b"Broken pipe",)
    assert any(message in result.stderr for message in expected), result.stderr


def test_preview_and_conversion_share_validated_style_config(tmp_path):
    config, source, output = (tmp_path / name for name in ("style.json", "input.md", "output.html"))
    style = {
        "template": {"fontFamily": "Arial", "fontSizePt": 12, "headingSizePt": 21},
        "colorScheme": {"text": "#123456", "heading": "#234567", "accent": "#345678"},
    }
    config.write_text(json.dumps(style), encoding="utf-8")
    source.write_text("# Heading", encoding="utf-8")
    args = ("--config", str(config))
    preview_args = ("--preview", "-", "--output-format", "html")
    preview = _run_cli(*args, *preview_args)
    assert preview.returncode == 0, preview.stderr
    assert b"Theme preview" in preview.stdout
    assert b"#234567" in preview.stdout
    assert preview.stdout.startswith(b"<!doctype html>")
    assert preview.stdout.endswith(b"</html>\n")
    assert _run_cli(*args, str(source), str(output)).returncode == 0
    assert "#234567" in output.read_text(encoding="utf-8")
    style["template"]["fontSizePt"] = True
    config.write_text(json.dumps(style), encoding="utf-8")
    invalid = _run_cli(*args, *preview_args)
    assert invalid.returncode == 2
    assert b"fontSizePt must be a number" in invalid.stderr
    assert invalid.stdout == b""
