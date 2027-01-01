import argparse
import importlib.util
import json
import platform
import sys
import traceback
from pathlib import Path
from typing import NoReturn

from . import __version__
from .cli_style import PREVIEW, load_style
from .models import COLOR_SCHEMES, FONT_FAMILIES, PRESETS, ColorScheme, ResourceLimits, Template
from .renderer import (
    SUPPORTED_INPUT_FORMATS,
    SUPPORTED_OUTPUT_FORMATS,
    _normalize_suffix,
    _read_input_bytes,
    format_content,
    format_file,
    get_format_capabilities,
    inspect_file,
)

_OPTIONAL_MODULES = {
    "docx": ("docx",),
    "odt": ("odf",),
    "pdf": ("pypdf", "reportlab"),
    "rtf": ("striprtf",),
}


def _diagnostics() -> dict[str, object]:
    capabilities = get_format_capabilities()
    return {
        "version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "formats": {
            extension: {"read": capability.can_read, "write": capability.can_write}
            for extension, capability in sorted(capabilities.items())
        },
        "optional_dependencies": {
            extra: {
                module: importlib.util.find_spec(module) is not None
                for module in modules
            }
            for extra, modules in sorted(_OPTIONAL_MODULES.items())
        },
    }


def _positive_integer(value: str) -> int:
    """Argparse converter for positive, decimal integer resource limits."""

    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive integer") from error
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


class _Parser(argparse.ArgumentParser):
    """Argument parser that separates usage, conversion, and cancellation exits."""

    json_errors = False

    def fail(self, message: str, code: int, kind: str, stack: str | None = None) -> NoReturn:
        if self.json_errors:
            error = {"kind": kind, "message": message, "exitCode": code}
            if stack is not None:
                error["stack"] = stack
            print(json.dumps({"error": error}), file=sys.stderr)
        elif stack is not None:
            print(stack, end="", file=sys.stderr)
        elif code == 130:
            print(f"\n{message}", file=sys.stderr)
        else:
            self.print_usage(sys.stderr)
            print(f"{self.prog}: error: {message}", file=sys.stderr)
        raise SystemExit(code)

    def error(self, message: str) -> NoReturn:
        self.fail(message, 2, "usage")


def _batch_jobs(inputs: list[str], directory: Path, suffix: str) -> list[tuple[str | None, str]]:
    """Plan batch destinations before conversion so collisions fail without writes."""

    if not directory.is_dir():
        raise ValueError("--output-dir must be an existing directory.")
    jobs = []
    names = set()
    for source in inputs:
        destination = directory / f"{Path(source).stem}{suffix}"
        key = destination.name.lower()
        if key in names:
            raise ValueError(f"Batch output name collision: {destination.name}")
        names.add(key)
        try:
            destination.lstat()
        except FileNotFoundError:
            jobs.append((source, str(destination)))
        else:
            raise ValueError(f"Batch output already exists: {destination}")
    return jobs


def main() -> None:
    """Parse CLI arguments, execute one conversion or informational command, and exit.

    File and stdin/stdout handling is intentionally sequential. Batch mode plans
    all destinations first but does not roll back completed files after a later
    failure. The process exits with 0 for success, 2 for usage/conversion errors,
    130 for cancellation, and 1 for unexpected or debug-mode failures.
    """

    parser = _Parser(
        prog="api-format-fix",
        description="Apply a reusable style to supported text-based document formats.",
    )
    parser.add_argument(
        "paths", nargs="*", metavar="PATH", help="Input and output paths (- for stdin/stdout)"
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="Print runtime, format, and optional-dependency information as JSON",
    )
    parser.add_argument("--preset", choices=sorted(PRESETS))
    parser.add_argument("--color-scheme", choices=sorted(COLOR_SCHEMES))
    parser.add_argument("--font-family", choices=FONT_FAMILIES)
    parser.add_argument(
        "--max-input-bytes",
        type=_positive_integer,
        help="Reject input larger than this many bytes",
    )
    parser.add_argument(
        "--max-pdf-pages",
        type=_positive_integer,
        help="Reject PDFs containing more than this many pages",
    )
    parser.add_argument(
        "--max-text-chars",
        type=_positive_integer,
        help="Reject documents extracting more than this many text characters",
    )
    parser.add_argument(
        "--max-decompressed-bytes",
        type=_positive_integer,
        help="Reject DOCX/ODT XML parts larger than this many decompressed bytes",
    )
    parser.add_argument(
        "--max-total-decompressed-bytes",
        type=_positive_integer,
        help="Reject DOCX/ODT archives exceeding this many decompressed bytes in total",
    )
    parser.add_argument(
        "--remove-hidden-characters",
        action="store_true",
        help="Explicitly remove suspicious invisible/control characters found in extracted text",
    )
    parser.add_argument(
        "--list-presets", action="store_true", help="List built-in presets and color schemes"
    )
    parser.add_argument("--debug", action="store_true", help="Show a traceback if formatting fails")
    parser.add_argument("--json-errors", action="store_true", help="Write CLI errors as JSON to stderr")
    parser.add_argument("--input-format", help="Override the input extension (required for stdin)")
    parser.add_argument("--output-format", help="Override the output extension (required for stdout or batch)")
    parser.add_argument("--output-dir", help="Batch mode: write each input to this existing directory")
    parser.add_argument("--config", type=Path, help="Load a JSON style configuration")
    parser.add_argument("--preview", metavar="OUTPUT", help="Render the sample theme to OUTPUT")
    argv = sys.argv[1:]
    option_end = argv.index("--") if "--" in argv else len(argv)
    # Parsing can fail before argparse returns the flag.
    parser.json_errors = "--json-errors" in argv[:option_end]
    args = parser.parse_intermixed_args(argv)
    parser.json_errors = args.json_errors

    if args.diagnostics:
        print(json.dumps(_diagnostics(), indent=2, sort_keys=True))
        return
    if args.list_presets:
        for name, template in PRESETS.items():
            print(
                f"{name}: {template.font_family}, {template.font_size_pt:g} pt, colors={template.color_scheme}"
            )
        print(f"Color schemes: {', '.join(COLOR_SCHEMES)}")
        print(f"Font families: {', '.join(FONT_FAMILIES)}")
        return
    if args.preview is not None and (
        args.paths or args.output_dir is not None or args.input_format is not None
    ):
        parser.error("--preview cannot be combined with input paths, --output-dir, or --input-format.")
    if args.output_dir is not None and not args.output_dir:
        parser.error("--output-dir must be an existing directory.")
    if args.output_dir is not None and (not args.paths or not all(args.paths) or "-" in args.paths):
        parser.error("--output-dir requires one or more file inputs.")
    if args.preview is None and args.output_dir is None and (
        len(args.paths) != 2 or not all(args.paths)
    ):
        if len(args.paths) > 2:
            parser.error(f"unrecognized arguments: {' '.join(args.paths[2:])}")
        parser.error("input and output paths are required unless --list-presets is used")
    jobs: list[tuple[str | None, str]]
    if args.preview is not None:
        jobs = [(None, args.preview)]
    elif args.output_dir is None:
        source, destination = args.paths
        jobs = [(source, destination)]
    else:
        jobs = []
    output = jobs[0][1] if jobs else ""
    if args.output_format is None and (output == "-" or args.output_dir is not None):
        parser.error("--output-format is required for stdout or batch conversion.")
    output_suffix = _normalize_suffix(
        args.output_format if args.output_format is not None else Path(output).suffix
    )
    if output_suffix not in SUPPORTED_OUTPUT_FORMATS:
        parser.error(f"Unsupported output format {output_suffix or '(no extension)'!r}.")
    if jobs and jobs[0][0] == "-" and args.input_format is None:
        parser.error("--input-format is required for stdin.")
    input_override = (
        None if args.input_format is None else _normalize_suffix(args.input_format)
    )
    if input_override is not None and input_override not in SUPPORTED_INPUT_FORMATS:
        parser.error(f"Unsupported input format {input_override or '(no extension)'!r}.")

    resource_limits = ResourceLimits(
        max_input_bytes=args.max_input_bytes,
        max_pdf_pages=args.max_pdf_pages,
        max_text_chars=args.max_text_chars,
        max_decompressed_bytes=args.max_decompressed_bytes,
        max_total_decompressed_bytes=args.max_total_decompressed_bytes,
    )
    try:
        preset: str | Template = "formal"
        colors: str | ColorScheme | None = None
        if args.config is not None:
            preset, colors = load_style(args.config)
        if args.output_dir is not None:
            jobs = _batch_jobs(args.paths, Path(args.output_dir), output_suffix)
        interactive = sys.stdin is not None and sys.stdin.isatty()
        for source, destination in jobs:
            remove_hidden = args.remove_hidden_characters
            in_memory = source is None or source == "-" or destination == "-"
            if interactive and not in_memory and not remove_hidden:
                findings = inspect_file(
                    source, resource_limits=resource_limits, input_format=input_override
                )
                if findings:
                    answer = input(
                        f"Found {len(findings)} suspicious invisible/control character(s). "
                        "Remove them before formatting? [y/N] "
                    )
                    remove_hidden = answer.strip().lower() in {"y", "yes"}
            options = {
                "preset": args.preset or preset,
                "color_scheme": args.color_scheme or colors,
                "font_family": args.font_family,
                "remove_hidden_characters": remove_hidden,
                "resource_limits": resource_limits,
            }
            if in_memory:
                max_bytes = resource_limits.max_input_bytes
                if source is None:
                    data, input_suffix = PREVIEW, ".md"
                elif source == "-":
                    data = _read_input_bytes(sys.stdin.buffer, max_bytes)
                    input_suffix = input_override
                else:
                    input_suffix = input_override or _normalize_suffix(Path(source).suffix)
                    if input_suffix not in SUPPORTED_INPUT_FORMATS:
                        raise ValueError(
                            f"Unsupported input format {input_suffix or '(no extension)'!r}."
                        )
                    with Path(source).open("rb") as stream:
                        data = _read_input_bytes(stream, max_bytes)
                rendered = format_content(data, input_suffix, output_suffix, **options)
                payload = rendered.encode("utf-8") if isinstance(rendered, str) else rendered
                if destination == "-":
                    sys.stdout.buffer.write(payload)
                else:
                    Path(destination).write_bytes(payload)
            else:
                format_file(
                    source, destination, input_format=input_override,
                    output_format=output_suffix, **options,
                )
            if destination != "-":
                print(f"Formatted {source if source is not None else 'theme preview'} -> {destination}")
    except KeyboardInterrupt:
        parser.fail("Cancelled.", 130, "cancelled")
    except (ImportError, OSError, ValueError) as error:
        parser.fail(
            str(error), 1 if args.debug else 2, "conversion",
            traceback.format_exc() if args.debug else None,
        )


if __name__ == "__main__":
    sys.exit(main())
