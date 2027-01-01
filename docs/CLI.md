# Python and Node.js command-line guide

For the publication-ready command reference and troubleshooting index, see
[the CLI reference wiki fallback](wiki/CLI-Reference.md).

Both packages install an `api-format-fix` command. By default it converts one
file to another and infers formats from the paths. Examples below use a
POSIX-style shell; for byte-exact binary pipes on Windows, use a shell that
supports native byte streams (such as PowerShell 7.4+ or `cmd.exe`).

## Explicit formats and streams

```sh
api-format-fix input.data output.bin --input-format html --output-format docx
api-format-fix - - --input-format md --output-format html < notes.md > notes.html
api-format-fix "café docs/entrée.md" "café docs/résultat.txt" --input-format html --output-format md
```

Use `-` as the input or output path for stdin or stdout. The corresponding
`--input-format` or `--output-format` is required. Format names are
case-insensitive and can include a leading dot. Files with format overrides
are read or written in that format regardless of their extension.
In the quoted-path example, `entrée.md` must contain HTML; `résultat.txt`
receives Markdown.

When `-` is the output path, stdout contains only document bytes: UTF-8 for
text and raw bytes for DOCX or PDF. Stream mode buffers the document rather
than converting incrementally; set `--max-input-bytes` to cap input. It never
prompts for hidden-character cleanup. Use `--remove-hidden-characters` to opt
in; warnings still go to stderr.

For binary input, empty or truncated DOCX data fails rather than producing a
converted document. For a binary round trip without mixing stderr into stdout:

```sh
api-format-fix - - --input-format md --output-format docx < notes.md > notes.docx &&
  api-format-fix - - --input-format docx --output-format md < notes.docx > restored.md
```

In a pipeline, check the converter's status, not just the downstream command's.
For example, Bash's `set -o pipefail` makes a pipeline fail if the converter
fails. When a downstream reader closes before the converter finishes writing,
the converter exits nonzero; the exact code and diagnostic can vary by runtime
and OS. Incomplete output should not be used, even if shell redirection already
created the destination.

## Batch conversion

```sh
api-format-fix --output-dir converted --output-format html first.md second.docx
```

Supply one or more file inputs and an existing output directory. Each output
uses its input's basename without the last extension, plus the requested
extension. Options and limits apply to every input. The CLI checks for
case-insensitive collisions within the batch and existing destination paths
before writing. It then processes files in order and stops at the first error;
completed outputs are not rolled back. Do not run concurrent writers against
the same destinations. Stdin and stdout are not supported in batch mode.

For example, if `first.md` and `third.md` are valid but `missing.md` does not
exist, the following exits nonzero, leaves `converted/first.html` in place,
and does not create `converted/missing.html` or `converted/third.html`:

```sh
mkdir converted
api-format-fix --output-dir converted --output-format html --json-errors \
  first.md missing.md third.md
```

Retry only the unfinished inputs after fixing the failure; including
`first.md` again would hit the existing-output check. If another process
needs a complete set, use a fresh staging directory and publish it only
after a successful exit:

```sh
stage=$(mktemp -d ./converted.XXXXXX) || exit 1
if api-format-fix --output-dir "$stage" --output-format html first.md third.md; then
  printf 'Batch ready: %s\n' "$stage"
else
  status=$?
  printf 'Batch failed; inspect or discard staging directory: %s\n' "$stage" >&2
  exit "$status"
fi
```

The CLI does not offer rollback. Staging keeps partial results separate
without changing the existing behavior for callers who keep completed files.

Both CLIs plan the batch before processing inputs sequentially. Conversion is
not streaming: input, parsed content, and output can occupy memory together,
and allocators may retain memory between files. Only interactive file-to-file
conversion without `--remove-hidden-characters` inspects the input separately
to decide whether to prompt. Non-interactive conversions still report hidden
characters during formatting. `--max-input-bytes` limits input bytes, not
total process memory or output size. Python reads bounded inputs in chunks,
so a high limit does not require a correspondingly large read buffer. See
[performance measurements](PERFORMANCE.md) for reproducible probes and their
limitations.

## Machine-readable errors

```sh
api-format-fix missing.md output.html --json-errors
```

With `--json-errors`, command errors reported by the CLI are written as one
JSON line on stderr:

```json
{"error":{"kind":"conversion","message":"The input file was not found.","exitCode":2}}
```

`kind` is `usage`, `conversion`, or `cancelled`. With `--debug`, a reported
conversion error includes a `stack` string. Use `kind` and `exitCode` for
automation; messages and stack traces are platform-specific. Warnings,
third-party diagnostics, and unexpected runtime failures outside the CLI's
error handlers are not part of the JSON protocol. Successful output and
exit codes are unchanged by `--json-errors`.
Check the process status before parsing stderr, and allow for non-JSON
diagnostics even with the flag enabled (for example, on a broken pipe).

`--diagnostics` is a separate informational command. Its
`optional_dependencies` object reports module/package discoverability without
loading them. Python reports `docx` (python-docx), `odf` (odfpy), `pypdf` and
`reportlab`, and `striprtf`. Node.js reports `pdfjs-dist` and `pdfkit`.
A `true` value does not guarantee the installed package works at runtime.

## Custom styles and previews

Pass `--config style.json` to load a UTF-8 JSON object with at least one of
`template` or `colorScheme`. A file can be shared by both CLIs:

```json
{
  "template": {
    "fontFamily": "Arial",
    "fontSizePt": 11,
    "headingSizePt": 18,
    "colorScheme": "navy"
  },
  "colorScheme": {
    "text": "#202124",
    "heading": "#274C77",
    "accent": "#336699",
    "background": "#FFFFFF"
  }
}
```

The template requires the font family and positive, finite sizes.
Its optional `colorScheme` names a built-in palette and defaults to `navy`.
An explicit custom palette overrides that built-in palette and requires
six-digit hex values for `text`, `heading`, and `accent`; `background`
defaults to white. Unknown fields and invalid values are rejected. Explicit
`--preset`, `--color-scheme`, and `--font-family` options override the
corresponding configured values; the configuration itself must still be valid.
Font and styling support varies by output format; Markdown and CV do not
display the palette.

```sh
api-format-fix input.md output.html --config style.json
api-format-fix --preview theme.html --config style.json
api-format-fix --preview - --output-format html --preset friendly > theme.html
```

Preview renders a built-in sample with a heading, paragraph, emphasis, and
list. It uses the normal renderers and styling options without reading an input
file. Preview cannot be combined with batch mode or input arguments.
