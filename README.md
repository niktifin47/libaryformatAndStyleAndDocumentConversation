# API Format Fix

API Format Fix is a cross-platform document conversion and restyling toolkit for Python, Node.js/TypeScript, and Android/Kotlin. It extracts usable text and document structure, applies reusable visual styles, and converts between Markdown, CV, TXT, HTML, reStructuredText, TeX, RTF, ODT, DOCX, and PDF. Format availability varies by platform; the current capability matrix below lists each implementation's support.

This README describes the current checkout, not necessarily a published
package. At the 2026-12-29 review, the latest GitHub release was `v0.3.0`;
later changes can share that version number without being in the release. See the
[release-boundary review](docs/OBJECTIVES_I_T.md#t06-release-boundary-review-2026-12-29)
before relying on checkout behavior in an installed package.

## Feature overview

- **Document conversion:** file and in-memory conversion through Python and TypeScript APIs, Kotlin/Android overloads, and Python/Node.js CLIs.
- **Broad format support:** Markdown, CV, TXT, HTML, reStructuredText, TeX, RTF, ODT, and DOCX/PDF readers plus Markdown, CV, HTML, DOCX, and PDF output, with platform-specific capability discovery.
- **Reusable styling:** `formal` and `friendly` presets, custom templates and colors, 100 spectrum palettes, supported font selection, and immutable OKLCH palettes with sRGB export and hue harmonization.
- **CLI automation:** JSON errors, stdin/stdout, explicit format overrides, batch output directories, custom style files, theme previews, diagnostics, version reporting, and debug traces.
- **Developer APIs:** `format_file` / `formatFile`, `format_content` / `formatContent`, parsing and rendering helpers, `inspect_file` / `inspectFile`, hidden-character cleanup, and shared format-capability models.
- **Unicode and fidelity handling:** semantic headings and lists, DOCX list numbering, escaped Markdown from non-Markdown input, escaped HTML, non-white document backgrounds, bold accent text, and optional caller-provided PDF fonts in the npm package.
- **Safer processing:** strict UTF-8 handling, configurable input/PDF/text/archive limits, ZIP expansion and compression safeguards, nesting limits, invisible-character inspection, typed cross-platform errors, and explicit optional-dependency errors.
- **Distribution and release support:** Python/PyPI packaging, npm packaging, an Android Gradle library, a self-contained Windows CLI ZIP, SBOMs, checksums, signed build provenance, CodeQL, and cross-platform CI.

Conversion is text- and structure-oriented rather than a full-fidelity document renderer. It does not preserve original page or table layout, embedded images, advanced formatting, or PDF OCR. The fidelity matrix below explains what content is retained for each conversion.

## Install

Python 3.10 or later is required. Install all document-format support with:

```shell
python -m pip install "./Linux_MacOs_Windows support[all]"
```

For development, activate a virtual environment, then upgrade pip before installing:

```shell
python -m pip install --upgrade pip
python -m pip install -e "./Linux_MacOs_Windows support[all,dev]"
```

RTF and ODT readers can also be installed separately with `.[rtf]` and `.[odt]`.

Install the package and all optional format dependencies from PyPI:

```shell
python -m pip install "LFSDC[all]"
```

The distribution is named `LFSDC`; the Python import remains `api_format_fix` and
the command remains `api-format-fix`. Pip downloads optional format dependencies
from its configured package index.

For a tagged GitHub release, install the wheel directly from GitHub:

```shell
python -m pip install "LFSDC[all] @ https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/releases/download/v0.3.0/lfsdc-0.3.0-py3-none-any.whl"
```

## Quick start

```python
from api_format_fix import format_file

format_file(
    "resume.cv",
    "resume.pdf",
    preset="formal",
    color_scheme="navy",
)
```

The `.cv` extension is treated as Markdown text, so headings and lists can be used in a CV source file.
`format_file` uses the paths supplied by the caller, including absolute paths outside the current working directory. Applications that accept paths from untrusted users should validate and constrain them to an allowed directory before calling the library.
For untrusted documents, `ResourceLimits` and the CLI's `--max-input-bytes`, `--max-pdf-pages`, `--max-text-chars`, `--max-decompressed-bytes`, and `--max-total-decompressed-bytes` options can reject oversized input or extraction. `max_decompressed_bytes` caps each DOCX/ODT XML package part, while `max_total_decompressed_bytes` caps the sum of all ZIP entries. ZIP archives with more than 10,000 entries, a central directory larger than 16 MiB, or a per-entry compression ratio above 900:1 are rejected. DOCX/ODT XML nesting is capped at 256 levels, HTML at 512 elements, and Python/npm RTF at 256 nested groups and 32-character control words. These are guardrails, not a parser sandbox; PDF page/text limits are checked after the PDF parser opens the file and do not bound its initial memory or CPU use. See [the security notes](docs/SECURITY.md) for a process-isolation example.

Synthetic benchmark commands and cross-platform evidence boundaries are documented in [Performance and cross-platform benchmark evidence](docs/PERFORMANCE.md). Benchmark timing and memory observations are host-specific and are not general guarantees.

```python
from api_format_fix import ResourceLimits, format_file

format_file(
    "input.docx",
    "output.html",
    resource_limits=ResourceLimits(
        max_input_bytes=20_000_000,
        max_pdf_pages=200,
        max_text_chars=2_000_000,
        max_decompressed_bytes=5_000_000,
        max_total_decompressed_bytes=40_000_000,
    ),
)
```

Use the command-line interface:

```shell
api-format-fix resume.md resume.docx --preset friendly
api-format-fix resume.pdf resume.html --color-scheme teal
api-format-fix resume.docx resume.html --max-input-bytes 20000000 --max-decompressed-bytes 5000000 --max-total-decompressed-bytes 40000000
api-format-fix resume.pdf resume.html --debug
api-format-fix --version
api-format-fix --diagnostics
api-format-fix --list-presets
```

For in-memory conversions, `format_content` accepts text or bytes. Markdown,
CV, TXT, HTML, reStructuredText, and TeX inputs accept strings or bytes; RTF,
ODT, DOCX, and PDF inputs use bytes. Markdown, CV, and HTML outputs are strings,
while DOCX/PDF outputs use bytes:

```python
from api_format_fix import format_content

html_document = format_content("# Resume", ".md", ".html")
pdf_document = format_content(b"# Resume", ".md", ".pdf")
markdown = format_content(pdf_document, ".pdf", ".md")
```

The CLI's `--debug` option prints a traceback for formatting errors; without it,
errors remain concise and include installation guidance for missing format extras.
`--version` prints the installed package version. `--diagnostics` prints JSON with
the Python/platform versions, supported input/output formats, and availability of
optional document-format dependencies; it does not import those dependencies.
The Python and Node.js CLIs use the same exit codes: `0` for success and
informational commands, `1` for unexpected or debug-mode failures, `2` for usage
or handled formatting errors, and `130` when an interactive prompt is cancelled.
See the [CLI guide](docs/CLI.md) for JSON errors, binary-safe stdin/stdout,
format overrides, batch conversion, custom style files, and theme previews.
For library use, see the [runnable API examples](docs/EXAMPLES.md),
[generated API references](docs/API_REFERENCE.md), and
[Objective E error migration guide](docs/ERROR_MIGRATION.md).

Supported inputs: `.md`, `.cv`, `.txt`, `.html`, `.rst`, `.tex`, `.rtf`, `.odt`, `.docx`, and `.pdf`.

Supported outputs: `.md`, `.cv`, `.html`, `.docx`, and `.pdf`.

### Conversion fidelity matrix

Each cell describes the input content available to that output renderer. `Text`
means extracted text only; `Headings` means recognized heading structure is
available; `Lists` means recognized list structure is available. The target
renderer restyles that content rather than retaining source styling or layout.
Rows marked `†` are unsupported as input on Android.

| Input \ output | `.md` | `.cv` | `.html` | `.docx` | `.pdf` |
| --- | --- | --- | --- | --- | --- |
| `.md` | Text + headings/lists | Text + headings/lists | Text + headings/lists | Text + headings/lists | Text + headings/lists |
| `.cv` | Text + headings/lists | Text + headings/lists | Text + headings/lists | Text + headings/lists | Text + headings/lists |
| `.txt` | Text + recognized headings/lists | Text + recognized headings/lists | Text + recognized headings/lists | Text + recognized headings/lists | Text + recognized headings/lists |
| `.html`† | Text + headings | Text + headings | Text + headings | Text + headings | Text + headings |
| `.rst`† | Text + headings | Text + headings | Text + headings | Text + headings | Text + headings |
| `.tex`† | Text + headings | Text + headings | Text + headings | Text + headings | Text + headings |
| `.rtf`† | Text only | Text only | Text only | Text only | Text only |
| `.odt`† | Text + headings | Text + headings | Text + headings | Text + headings | Text + headings |
| `.docx` | Text + headings/lists | Text + headings/lists | Text + headings/lists | Text + headings/lists | Text + headings/lists |
| `.pdf` | Text layer only | Text layer only | Text layer only | Text layer only | Text layer only |

Markdown/CV outputs represent recognized structure with Markdown syntax. HTML
output uses escaped text and semantic elements; DOCX/PDF output rebuilds
paragraphs, headings, lists, and selected colors. DOCX images are omitted.
PDF input has no OCR, and PDF output depends on the selected font's glyph
coverage; unsupported glyphs may be
replaced with placeholders. On Android, supported characters neighboring an
unsupported glyph, combining mark, control, or emoji/ZWJ sequence are retained;
only the renderer's unsupported characters or documented fallback are
affected. Android supports only `.md`, `.cv`, `.txt`, `.docx`, and `.pdf` as
inputs.

#### Verified extraction boundaries

The [synthetic extraction fixtures](test-fixtures/extraction-fidelity.json)
contain no third-party documents and can be redistributed with this repository
under its license. They verify the following cases through conversion to
Markdown (and to HTML for DOCX links):

| Input and case | Observed extraction |
| --- | --- |
| DOCX nested lists and numbering | Items stay in document order without nesting. In the mixed numbered/bulleted sample, the numbered run starts again after the bullet. An intervening body paragraph also starts a new run, even when the numbering ID is reused. A new numbering ID with an explicit start override uses that start. |
| DOCX tables | Nonempty cell paragraphs are emitted in row and cell order; empty cells leave no placeholder. Python skips nested-table cells but keeps the surrounding outer-cell paragraphs. npm and Android extract nested-cell paragraphs in document order. No platform preserves the table layout. |
| DOCX headers, footers, and footnotes | Body text is retained; the sampled header, footer, footnote body, and footnote marker are omitted. |
| DOCX tracked changes | All three omit deleted text. Python also omits inline tracked insertions in the sample; npm and Android retain them. This is not a full revision-history or accept/reject operation. |
| DOCX hyperlinks | The label is retained as plain text in Markdown and HTML. The relationship destination is omitted; the conversion does not recreate the link. |
| ODT whitespace | Python and npm keep internal repeated spaces, tabs, and line breaks in paragraph order; an empty paragraph does not add a placeholder. |
| RTF Unicode | Python and npm decode the sampled `\u` escapes with group-scoped `\uc0`, `\uc1`, and `\uc2` fallback lengths, suppressing the fallback characters and restoring the outer setting on group exit. |
| PDF columns | Two pages have identical visual columns but different content stream orders. Extracted word order follows the stream in the sample, not a reconstruction of column reading order. Spacing and reading order are not guaranteed. |

These are observed behaviors, not layout or compatibility guarantees for other
document structures. Aligning the Python nested-table or tracked-insertion
behavior, continuing list numbering across interruptions, or reconstructing
PDF reading order would change existing output and should be considered
separately rather than silently introduced.

When converting non-Markdown input to Markdown, punctuation that could be interpreted as markup is backslash-escaped in text blocks. Markdown and CV input retain their existing markup.

HTML, reStructuredText, and TeX readers extract common visible text and headings; they do not preserve layout or every markup construct. Python and npm HTML readers decode character references and omit `<head>`, `<script>`, `<style>`, `<template>`, and comments. Android does not read HTML input.

RTF readers preserve extracted text only. ODT readers also recognize headings,
but do not preserve source layout. RTF honors supported ANSI code pages, falls
back to Windows-1252 for unknown declarations, and tolerates malformed legacy
byte sequences.

DOCX and PDF input/output also extract and rebuild text; they do not preserve page layout, table layout, images, embedded content, or advanced formatting. DOCX table cell text is extracted in row order as separate paragraphs. Embedded images and their alt text are omitted. DOCX numbering definitions distinguish ordered from bulleted lists. Separate ordered lists retain their start numbers in HTML, DOCX, and PDF output and in written Markdown markers. Nested list levels are flattened. DOCX readers preserve run tabs and convert text-wrapping and carriage-return breaks to newlines. They omit page-break markers and deleted revision text, and ignore tab stops. Android PDF output wraps long tokens at character boundaries to keep glyphs inside page margins, preserving explicit newline boundaries and indentation text.

PDF input rejects encrypted PDFs with a contextual error. A scanned PDF without a text layer produces empty text; OCR is not included. Python-generated PDF list bullets extract as visible bullet characters, not control characters.

Python uses `python-docx` for DOCX, `pypdf` for PDF input, ReportLab for PDF output, `striprtf` for RTF, and `odfpy` for ODT. Optional imports remain lazy, and a missing dependency names the extra to install.

Applications can query the immutable format matrix and supported-extension sets instead of maintaining their own lists:

```python
from api_format_fix import (
    SUPPORTED_INPUT_FORMATS,
    SUPPORTED_OUTPUT_FORMATS,
    get_format_capabilities,
)

pdf = get_format_capabilities()[".pdf"]
assert pdf.can_read and pdf.can_write
assert pdf.read_extra == pdf.write_extra == "pdf"
```

`read_extra` and `write_extra` identify the optional installation extra required for each operation, or `None` when no optional extra is needed.
The `canRead`/`canWrite` flags match across the three APIs for their shared
formats; optional dependency metadata is platform-specific and is not exposed
by the Android capability model.

For guidance on heading and list semantics, document language, print
contrast, and tagged PDF limitations, see
[Accessibility of generated documents](docs/ACCESSIBILITY.md).

## Kotlin and Android

The `android` Gradle module provides a native Kotlin API for Android (minimum SDK 23). Android currently supports `.md`, `.cv`, `.txt`, `.docx`, and `.pdf` inputs, and `.md`, `.cv`, `.html`, `.docx`, and `.pdf` outputs. Unlike the Python package, Android does not support HTML, reStructuredText, TeX, RTF, or ODT input. Those formats are explicitly gated: attempts to read them fail with `UnsupportedFormatException`, and the Android capability API reports no read capability for them. Add the module to an Android project and call:

```kotlin
val html = ApiFormatFix.formatText("# Resume", ".md", ".html")
val pdf = ApiFormatFix.formatContent(
    context,
    "# Resume".toByteArray(Charsets.UTF_8),
    ".md",
    ".pdf",
)
```

Text input/output uses `formatText`; `formatContent` handles byte input and output, including DOCX and PDF. PDF support uses PDFBox Android.
`formatFile(context, inputFile, outputFile)` infers formats from file extensions
and replaces the destination only after conversion and temporary-file writing
succeed. See [Android file handling](docs/ANDROID_INTEGRATION.md#file-conversion)
for memory, path, and durability limitations.
Android DOCX output rejects XML-forbidden controls and unpaired surrogates with
`DocumentParseException`. Opt-in hidden-character cleanup runs first, preserves
list starts/restarts, and does not silently sanitize characters outside its
documented scope. See [the error contract](docs/ERROR_MIGRATION.md#android-comniktifin47apiformatfix).
Android DOCX input also rejects incomplete parsed XML and inconsistent ZIP
metadata rather than returning partial text.
Android HTML still uses browser-default heading sizes: `headingSizePt` affects
DOCX/PDF, not HTML. Changing that appearance (W03) is deferred.
Positive finite `fontSizePt` and `headingSizePt` values are accepted without an
arbitrary library cap. Callers are responsible for choosing practical sizes;
the renderer may wrap or paginate extreme positive values while retaining valid
output structure and extracted text.
See [Android integration](docs/ANDROID_INTEGRATION.md) for local Gradle module
integration and the Maven Central release coordinates.

Empty and whitespace-only text produce an empty Markdown result, a valid HTML
container, a valid one-page empty PDF, and a valid empty DOCX. Reading those
generated PDF/DOCX artifacts back produces empty Markdown. Explicitly
unsupported extensions still fail with `UnsupportedFormatException`; they do
not become empty plain-text conversions.

`ApiFormatFix.getFormatCapabilities()` returns an immutable map keyed by file
extension. Each `FormatCapability` reports whether Android can read and write
that format, so applications can discover platform support without maintaining
their own extension lists:

```kotlin
val pdf = ApiFormatFix.getFormatCapabilities().getValue(".pdf")
check(pdf.canRead && pdf.canWrite)
```

Configure `ResourceLimits` when processing untrusted files:

```kotlin
val limits = ResourceLimits(
    maxInputBytes = 20_000_000,
    maxPdfPages = 200,
    maxTextChars = 2_000_000,
    maxDecompressedBytes = 40_000_000,
    maxTotalDecompressedBytes = 80_000_000,
)
val findings = ApiFormatFix.inspectContent(context, documentBytes, ".docx", limits)
val markdown = ApiFormatFix.formatContent(
    context,
    documentBytes,
    ".docx",
    ".md",
    resourceLimits = limits,
    removeHiddenCharacters = true,
)
```

All limits default to `null` (unlimited). `maxDecompressedBytes` applies separately to the DOCX `word/document.xml`, `word/styles.xml`, and `word/numbering.xml` entries; `maxTotalDecompressedBytes` caps the sum of all DOCX ZIP entries. ZIP compression ratios above 900:1, more than 10,000 entries, and central directories larger than 16 MiB are rejected. DOCX XML nesting is capped at 256 levels. PDF page and text limits are checked during extraction, but PDFBox must load the PDF first, so they do not bound parser memory or CPU. Inspect findings are returned without changing content; cleanup is opt-in and preserves emoji joiners. Limits are not a parser sandbox: callers should constrain input paths and isolate processing of hostile files. The Python, Kotlin, and TypeScript implementations are maintained as separate libraries.

### Resource limit names and units

The Python API uses `snake_case`; TypeScript and Kotlin use `camelCase`.
The limits are unset by default. When provided, each value must be a positive
integer; invalid values raise `InvalidOptionError` in Python/Node.js or
`InvalidOptionException` in Kotlin with the field name and
“must be a positive integer when set” message.

| Purpose | Python | TypeScript / Kotlin | Unit and scope |
| --- | --- | --- | --- |
| Input size | `max_input_bytes` | `maxInputBytes` | Bytes; string input is measured as UTF-8 |
| PDF pages | `max_pdf_pages` | `maxPdfPages` | Pages |
| Extracted text | `max_text_chars` | `maxTextChars` | Unicode code points |
| Per-part decompression | `max_decompressed_bytes` | `maxDecompressedBytes` | Bytes for each XML part read from DOCX/ODT; Android supports DOCX |
| Archive total decompression | `max_total_decompressed_bytes` | `maxTotalDecompressedBytes` | Sum of uncompressed bytes across all DOCX/ODT archive entries |

## npm and Node.js

The `npm package` directory contains a native TypeScript implementation for Node.js 22.13 or later, named `@niktifin42/api-format-fix`. It has no Python dependency and supports the same input and output formats, presets, color schemes, hidden-character scan, and resource limits as the Python package, through an asynchronous API:

```ts
import { formatFile } from "@niktifin42/api-format-fix";

await formatFile("resume.cv", "resume.pdf", { preset: "formal", colorScheme: "navy" });
```

DOCX, ODT, and RTF need no extra packages; PDF input and output use the optional `pdfjs-dist` and `pdfkit` packages. See [npm package/README.md](npm%20package/README.md) for installation, the API, the `api-format-fix` command, and the deliberate differences from the Python package.

## Platform and distribution support

| Platform or ecosystem | Available support |
| --- | --- |
| Windows x64 | Python package, plus a self-contained CLI EXE distributed inside a ZIP. Keep the ZIP as the only native artifact for now; MSI installation/update lifecycle and x86 dependency packaging are not justified by current demand. |
| Linux | Python package. CI checks Ubuntu 22.04/24.04, Debian, Fedora, and Arch Linux containers; distro installers and desktop-environment integrations are not provided. |
| macOS | Python package, covered by the CI OS matrix. No native macOS installer is provided. |
| npm / Node.js | Native TypeScript package `@niktifin42/api-format-fix` in `npm package` (Node.js 22.13 or later). Publishing it to npm is a maintainer-approved GitHub Actions step. |
| iOS | No iOS runtime or native package is provided. |
| Android / Kotlin | Native Kotlin Android library in `mobile development support/android` (minimum SDK 23). Maven Central release configuration is described in the [Android integration guide](docs/ANDROID_INTEGRATION.md). |

## Presets and colors

Built-in presets:

| Preset | Font | Size | Default color scheme |
| --- | --- | ---: | --- |
| `formal` | Times New Roman | 11 pt | `navy` |
| `friendly` | Arial | 11 pt | `teal` |

Built-in color schemes include `navy`, `teal`, and 100 distinct generated palettes, `spectrum-001` through `spectrum-100`. In Python, `format_file` also accepts custom `Template` and `ColorScheme` objects. Use `font_family` in Python or `--font-family` in the CLI to choose among the supported font-family names. Twenty-one additional freely licensed font family names are provided: Alegreya, Atkinson Hyperlegible, Carlito, DejaVu Sans, Fira Sans, IBM Plex Sans, Inter, Lato, Liberation Sans, Merriweather, Montserrat, Noto Sans, Noto Serif, Nunito, Open Sans, PT Sans, Poppins, Roboto, Source Sans 3, Source Serif 4, and Ubuntu. Arial and Times New Roman remain available for compatibility. The library does not bundle font files; font availability depends on the target system. PDF output uses ReportLab's built-in Helvetica or Times family, so other selected font names do not embed or provide fonts for PDF output.

#### International text and PDF fonts

| Output | Text fidelity | Visual fidelity |
| --- | --- | --- |
| Markdown (text) | Preserves Unicode code points in logical order in retained text, including combining marks, emoji joiners and variation selectors, mixed-direction text, and CJK. Markdown escaping and whitespace rules still apply. | Presentation depends on the viewer. |
| HTML | Preserves the same logical text in escaped markup. | Browser fonts, fallback, bidirectional layout, and shaping determine the visual result. |
| DOCX | Preserves the same logical text in supported document structures. | The word processor chooses available fonts and substitutions and controls layout and shaping. |
| PDF | Extractable text depends on the font's glyph coverage and PDF text mapping. Visual order and extraction order may differ. | No guaranteed complex-script shaping, bidirectional layout, emoji presentation, or automatic fallback with embedded fonts. |

With built-in PDF fonts, Python can emit black-square placeholders for CJK,
Cyrillic, and emoji. Android emits `?` for unsupported glyphs, and npm normally
replaces characters outside Windows-1252 with `?`. Only npm exposes caller-
provided PDF font embedding. Use a font that covers your text and permits PDF
embedding and distribution; font coverage alone does not ensure correct
Arabic or Indic shaping. See the [npm font options](npm%20package/README.md#presets-and-colors)
and the [international text validation notes](docs/OBJECTIVES_I_T.md#objective-m-international-text-and-pdf-fonts-p2).

### Errors

The libraries expose equivalent error categories while preserving their
platform's established built-in exception compatibility:

| Condition | Python | npm / Node.js | Kotlin / Android |
| --- | --- | --- | --- |
| Unsupported format | `UnsupportedFormatError` (`ValueError`) | `UnsupportedFormatError` (`ApiFormatFixError`) | `UnsupportedFormatException` (`IllegalArgumentException`) |
| Invalid preset, color, or option | `InvalidOptionError` (`ValueError`) | `InvalidOptionError` (`ApiFormatFixError`) | `InvalidOptionException` (`IllegalArgumentException`) |
| Malformed or encrypted document | `DocumentParseError` (`ValueError`) | `DocumentParseError` (`ApiFormatFixError`) | `DocumentParseException` (`IllegalArgumentException`) |
| Configured resource limit exceeded | `ResourceLimitError` (`ValueError`) | `ResourceLimitError` (`ApiFormatFixError`) | `ResourceLimitException` (`IllegalArgumentException`) |
| Optional format dependency missing | `MissingDependencyError` (`ImportError`; `package_name`) | `MissingDependencyError` (`ApiFormatFixError`; `packageName`) | Not applicable; Android format dependencies are not optional peers |

Python and npm provide an `ApiFormatFixError` base class. Kotlin retains
`IllegalArgumentException` compatibility for unsupported formats and invalid
options rather than introducing a second throwable base class. Wrong input
types remain ordinary `TypeError`s in Python and npm; Kotlin distinguishes text
and byte input with overloads.

### OKLCH palettes

Python, Node, and Android also provide immutable `OklchColor` and `OklchPalette`
values. Create and change the source palette without losing its OKLCH components;
export derives a separate six-digit sRGB color scheme. Existing hex schemes,
named presets, and CLI options continue to work unchanged. The CLI accepts
registered scheme names, not custom OKLCH values.

```python
from dataclasses import replace
from api_format_fix import OklchColor, OklchPalette, format_content

ink = OklchColor(0.25, 0.02, 250)
teal = OklchColor(0.7, 0.1, 180)
palette = OklchPalette("custom", text=ink, heading=teal, accent=teal)
modified = replace(palette, heading=OklchColor(0.5, 0.1, 30))
harmonized = modified.harmonize(reference_hue=30, strength=0.5)
html = format_content("# Hello", ".md", ".html", color_scheme=harmonized)
assert palette.heading == teal  # the source remains OKLCH
```

In Kotlin, convert a copy to an sRGB snapshot for the existing custom-template
formatting overload:

```kotlin
val ink = OklchColor(0.25, 0.02, 250.0)
val teal = OklchColor(0.7, 0.1, 180.0)
val palette = OklchPalette("custom", ink, teal, teal)
val modified = palette.copy(heading = OklchColor(0.5, 0.1, 30.0))
val harmonized = modified.harmonize(referenceHue = 30.0, strength = 0.5)
val template = FormatTemplate("custom", "Arial", 11f, 16f, "custom")
val html = ApiFormatFix.formatText("# Hello", "md", "html", template, harmonized.toColorScheme())
check(palette.heading == teal)
```

Node accepts `OklchPalette` directly; see its
[example](npm%20package/README.md#oklch-palettes).

Lightness must be finite and in `[0, 1]`, chroma finite and nonnegative, and hue
finite in degrees. Hue is normalized on export, not in the stored value. The
converter uses OKLab/D65 and the [CSS Color 4 sRGB transfer functions](https://www.w3.org/TR/css-color-4/).
For out-of-gamut colors it holds lightness and hue fixed, caps the search range
at chroma 4, and bisects chroma 32 times. Linear sRGB channels within `1e-7`
of the gamut are treated as in gamut, then clamped and rounded to the nearest
8-bit value with halves rounded upward. Alpha and ICC color profiles are not
supported. Export does not embed the original OKLCH data: keep the source
palette if it will be edited again. Custom sRGB schemes and caller-owned format
or conversion adapters remain available.

`harmonize(reference_hue, strength)` returns a new palette, moving every
chromatic role along the shortest hue arc toward the reference by a fraction
in `[0, 1]`. An exactly opposite hue moves clockwise. Lightness, chroma and
neutral colors remain unchanged; zero strength is a no-op. Check contrast again
after harmonization and export.

| Output | Palette roles |
| --- | --- |
| HTML | text, heading, accent for strong text, background |
| DOCX/PDF | text, heading, accent for strong text, page background |
| Markdown/CV | plain text; no palette styling |

DOCX and PDF now apply non-white backgrounds by default; this can change the
appearance of documents created with existing custom hex schemes. White keeps
the previous appearance. DOCX viewers may not display or print document
backgrounds unless their settings allow it. Nonempty single-line `**strong**`
spans in headings, paragraphs, and lists are rendered as bold accent-colored
text in DOCX/PDF; unmatched delimiters remain literal. This changes previous
DOCX/PDF output, which retained the `**` markers literally. Markdown/CV output
is unchanged. Check text/background contrast
after gamut conversion; custom palettes are not automatically accessibility
validated. ODT remains input-only where supported; PPTX and XLSX are unsupported.

## Unicode inspection and safety limits

Extracted text is scanned for Unicode control/format characters that can be invisible, including bidirectional controls, zero-width spaces, and unusual Unicode whitespace. Findings are reported as Python `UserWarning`s and are available through `inspect_document` / `inspect_file`. The CLI asks before cleanup interactively; use `--remove-hidden-characters` for an explicit non-interactive opt-in. Cleanup preserves the zero-width joiner used in emoji sequences, removes flagged controls, and normalizes unusual whitespace to a standard space. No content is modified by default.

This character scan is a review aid, **not malware detection or a security guarantee**. It cannot determine whether a character, font, color, signature, image, 3D asset, animation frame, or embedded object is malicious. This library does not inspect images, 3D models, animations, or digital signatures; it does not anonymize, validate, or protect signatures against copying or identity fraud. Do not rely on it to verify document authenticity or prevent phishing, malware, or identity theft. Integrating add-ons or modifying the code may introduce additional security risks; review dependencies and changes independently. Configure `ResourceLimits` and isolate processing when handling untrusted files.

On Android, use `inspectText` or `inspectContent` to get findings; formatting does not emit warnings.

## Development

```shell
cd "Linux_MacOs_Windows support"
python -m pytest
python -m ruff check .
python -m build
```

From the repository root, the TypeScript package is validated separately (Node.js 22.18 or later, because the tests run TypeScript directly):

```shell
cd "npm package"
npm ci
npm run typecheck
npm test
npm run build
```

Pull requests and pushes to main run tests for changed platforms only. Python checks cover Linux, Windows, and macOS with Python 3.10 through 3.14 and Linux distribution containers; Android runs tests, build, and lint; npm is type-checked, tested, built, and packed on Node.js 22 and 24. Changes to shared CI configuration run all platform checks. The stable `CI` summary fails if change detection or any required job fails. CodeQL analyzes affected languages on changes and all languages on its weekly schedule; PRs with no platform changes run Python CodeQL for the required code-scanning check. See [Contributing](CONTRIBUTING.md) for local commands and diagnostics.

The single **Coordinated Maven and PyPI release** workflow is dispatched
manually from `main`. It requires an exact checked commit, an existing matching
Python release tag, separate Python and Maven versions, and successful checks
on that commit. It reuses the release builder for Python distributions, the
Windows CLI ZIP, and SBOMs, then publishes only when the explicit approval
input and verified publisher-readiness gates are enabled. Pushing a tag alone
does not publish packages.

The coordinated workflow also generates checksums and Winget manifests and
attaches release assets to a GitHub Release. Submit generated manifests to
[microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs) to make
`winget install niktifin47.APIFormatFix` available after Microsoft accepts the
package. No WinGet submission or npm publication is made by this repository's
workflow; both require maintainer-controlled registry accounts and review. See
the [npm release checklist](CONTRIBUTING.md#npm-release-checklist) for package
validation, publishing, and provenance.

GitHub Releases include a CycloneDX 1.6 JSON SBOM (`<artifact>.cdx.json`) for
each Python wheel, source archive, and Windows CLI ZIP. Each SBOM records the
artifact's SHA-256 and is itself covered by `SHA256SUMS.txt`. The Python SBOMs
identify the distribution without counting optional install-time dependencies
as bundled. The Windows SBOM identifies CPython and installed Python packages
matched to files or modules in the executable; it is marked incomplete and
is not a full inventory of native libraries. SBOMs are not uploaded to PyPI.
Use `Linux_MacOs_Windows support/scripts/verify_release_sboms.py` with the
downloaded artifacts and SBOMs to check schema, artifact hashes, identities, and
the documented inventory boundaries.

The coordinated release workflow also records signed SLSA build provenance
for the Python wheels and Windows CLI ZIP in GitHub. The PyPI publisher
separately produces a `.publish.attestation` file for each Python distribution;
the workflow attaches those files to the GitHub Release, but they are not a
replacement for verifying the wheel's GitHub build attestation. Verify a
coordinated-release wheel or ZIP with an authenticated GitHub CLI. Substitute
the file path and exact approved commit:

```bash
gh attestation verify "PATH_TO_DOWNLOADED_FILE" \
  --repo niktifin47/libaryformatAndStyleAndDocumentConversation \
  --signer-workflow \
  niktifin47/libaryformatAndStyleAndDocumentConversation/.github/workflows/coordinated-release.yml \
  --source-ref refs/heads/main --source-digest FULL_APPROVED_COMMIT \
  --deny-self-hosted-runners
```

For the released wheel and Windows ZIP together, use
`Linux_MacOs_Windows support/scripts/verify_release_attestations.py`; it
enforces the same repository, workflow, commit, and runner policy for both
files. Historical tag-triggered attestations can still be checked by omitting
`--commit` from the script and specifying the old signer workflow and tag ref.

```shell
python "Linux_MacOs_Windows support/scripts/verify_release_attestations.py" . \
  --version X.Y.Z --tag vX.Y.Z --commit FULL_APPROVED_COMMIT
```

This checks the exact file bytes against a signed attestation from the workflow
run on the approved commit. It does not cover source archives, SBOMs, or
releases made before attestations were enabled, and does not establish
reproducibility.

## License

BSD 3-Clause. See [LICENSE](LICENSE).
