# CLI Reference

This page describes the public behavior of `api-format-fix` in API Format Fix
`0.3.0`. It was checked against the Python and Node.js `--help` and `--version`
outputs and the argument parsers.

## Installation

Python 3.10 or later:

```shell
python -m pip install "./Linux_MacOs_Windows support[all]"
```

Node.js 22.18 or later:

```shell
npm install @niktifin47/api-format-fix
```

Both packages expose `api-format-fix`.

## Synopsis

```text
api-format-fix [options] <input> <output>
api-format-fix [informational-options]
```

Use `-` for stdin or stdout. The matching format override is required.

## Global options

| Option | Type | Default | Behavior |
| --- | --- | --- | --- |
| `-h`, `--help` | flag | off | Print help and exit 0. |
| `--version` | flag | off | Print the package version and exit 0. |
| `--diagnostics` | flag | off | Print JSON runtime, format, and optional-dependency information. |
| `--preset` | choice | `formal` | Select `formal` or `friendly`. |
| `--color-scheme` | choice | preset-dependent | Select a built-in palette or `spectrum-001` through `spectrum-100`. |
| `--font-family` | choice | preset-dependent | Select a supported font-family name. |
| `--max-input-bytes` | positive integer | unlimited | Reject input larger than this byte count. |
| `--max-pdf-pages` | positive integer | unlimited | Reject PDF inputs above this page count. |
| `--max-text-chars` | positive integer | unlimited | Reject extracted text above this character count. |
| `--max-decompressed-bytes` | positive integer | unlimited | Reject each DOCX/ODT XML part above this decompressed size. |
| `--max-total-decompressed-bytes` | positive integer | unlimited | Reject an archive above this total decompressed size. |
| `--remove-hidden-characters` | flag | off | Remove suspicious Unicode controls and normalize unusual whitespace. |
| `--list-presets` | flag | off | Print presets, color schemes, and font families. |
| `--debug` | flag | off | Include a traceback for formatting failures. |
| `--json-errors` | flag | off | Emit one JSON error object to stderr for handled CLI errors. |
| `--input-format` | format name | inferred | Override input format; required for stdin. |
| `--output-format` | format name | inferred | Override output format; required for stdout or batch mode. |
| `--output-dir` | existing directory | unset | Convert multiple file inputs into an existing directory. |
| `--config` | JSON file | unset | Load template and color settings. |
| `--preview` | output path | unset | Render a theme sample without an input file. |

There are no verified environment variables or configuration-file defaults.
Flags are applied directly to the invocation. For style values, explicit
`--preset`, `--color-scheme`, and `--font-family` options override matching
values loaded by `--config`; the loaded configuration must still be valid.

## File conversion

```shell
api-format-fix resume.md resume.pdf --preset formal --color-scheme navy
api-format-fix input.docx output.html --max-input-bytes 20000000
```

Formats are inferred from extensions unless overridden. Supported input and
output sets vary by implementation; use `--diagnostics` or the library capability
API to query the installed build.

## Stdin and stdout

```shell
api-format-fix - - --input-format md --output-format html < notes.md > notes.html
api-format-fix - - --input-format md --output-format docx < notes.md > notes.docx
```

Both formats must be specified explicitly. stdout is binary for DOCX/PDF and
UTF-8 text for Markdown/CV/HTML. Conversion is buffered rather than streamed.

## Batch conversion

```shell
api-format-fix --output-dir converted --output-format html first.md second.docx
```

The directory must already exist. Output names use each input basename and the
selected output extension. Existing destinations and case-insensitive basename
collisions are rejected before conversion starts. Conversion then proceeds in
order and does not roll back completed files after a later failure.

## Style configuration

```shell
api-format-fix input.md output.docx --config style.json
```

The JSON file must contain at least `template` or `colorScheme`. Example:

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

Custom palette colors must be six-digit hex strings. Unknown fields and invalid
numbers or font names are rejected.

## Informational commands

```shell
api-format-fix --version
api-format-fix --diagnostics
api-format-fix --list-presets
api-format-fix --preview theme.html
```

`--preview` renders a fixed sample document and cannot be combined with input
paths, `--input-format`, or `--output-dir`.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success or informational command. |
| 1 | Unexpected or debug-mode failure. |
| 2 | Usage or handled conversion error. |
| 130 | Cancellation. |

## JSON errors

```shell
api-format-fix missing.md output.html --json-errors
```

Handled errors are written as one JSON object on stderr:

```json
{"error":{"kind":"conversion","message":"The input file was not found.","exitCode":2}}
```

Kinds are `usage`, `conversion`, or `cancelled`. Third-party diagnostics and
some broken-pipe or runtime failures may remain outside this protocol.

## Limitations

- Conversion is text/structure oriented; source page layout, images, and advanced
  formatting are not preserved.
- Resource limits constrain declared input and extraction work, not process
  memory or every third-party parser. Use process isolation for hostile input.
- PDF text and visual fidelity depend on the selected font and runtime.
- Batch mode has no rollback.
