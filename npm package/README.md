# @niktifin42/api-format-fix

Extract text from common document formats and restyle it with reusable presets, in Node.js. This is the native TypeScript port of the [Python library](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation#readme); it has no Python dependency.

It reads Markdown, CV, TXT, HTML, reStructuredText, TeX, RTF, ODT, DOCX, and PDF, and writes Markdown, CV, HTML, DOCX, or PDF. Conversion extracts **text and headings/lists only**; DOCX table cell text is emitted in row order as separate paragraphs, while images and their alt text are omitted and original page layout, table layout, and advanced formatting are not preserved.

## Install

The published package requires Node.js 22.13 or later, whether you use ESM `import` or CommonJS `require()`.

```shell
npm install @niktifin42/api-format-fix
```

Everything except PDF works with that one install. PDF support uses optional peer dependencies that are loaded only when a PDF is read or written:

```shell
npm install pdfkit pdfjs-dist
```

A missing optional package raises a `MissingDependencyError` naming the package to install.

## Quick start

```ts
import { formatContent, formatFile } from "@niktifin42/api-format-fix";

await formatFile("resume.cv", "resume.pdf", { preset: "formal", colorScheme: "navy" });

const html = await formatContent("# Resume", ".md", ".html"); // string
const docx = await formatContent("# Resume", ".md", ".docx"); // Uint8Array
const markdown = await formatContent(docx, ".docx", ".md");
```

`.cv` is treated as Markdown, so headings and lists work in a CV source file. Format arguments accept names with or without the leading dot.

`formatContent` accepts a string or bytes for Markdown, CV, TXT, HTML, reStructuredText, and TeX input; RTF, ODT, DOCX, and PDF input must be bytes (`Uint8Array` or `Buffer`). Markdown, CV, and HTML output is a string; DOCX and PDF output is a `Uint8Array`. All conversion functions are asynchronous.

Command line:

```shell
npx @niktifin42/api-format-fix resume.md resume.docx --preset friendly
api-format-fix resume.pdf resume.html --color-scheme teal --max-input-bytes 20000000
api-format-fix --list-presets
api-format-fix --diagnostics
```

Options: `--preset`, `--color-scheme`, `--font-family`, `--max-input-bytes`, `--max-pdf-pages`, `--max-text-chars`, `--max-decompressed-bytes`, `--max-total-decompressed-bytes`, `--remove-hidden-characters`, `--debug`, `--version`. Errors are concise unless `--debug` is given.

The Python and Node.js CLIs use the same exit codes: `0` for success and
informational commands, `1` for unexpected or debug-mode failures, `2` for usage
or handled formatting errors, and `130` when an interactive prompt is cancelled.
Use `--json-errors` for structured errors, `-` with explicit format options for
stdin/stdout, `--output-dir` for batch conversion, and `--config` and `--preview`
for custom styling. See the [shared CLI guide](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/blob/main/docs/CLI.md)
for the option syntax, style schema, and examples.

## API

| Export | Purpose |
| --- | --- |
| `formatFile(input, output, options?)` | Format a file; the output format comes from the destination extension. Resolves to the output path. |
| `formatContent(data, inputFormat, outputFormat, options?)` | Format in-memory content. |
| `inspectFile(path, limits?)` / `inspectDocument(document)` | Report invisible or control characters. |
| `removeSuspiciousCharacters(document)` | Return a cleaned copy of a document. |
| `parseMarkdown`, `parseHtml`, `parseRst`, `parseTex` | Parse text into a `Document` of blocks. |
| `renderDocument(document, format, style?)` | Render a `Document` as Markdown/CV/HTML text. |
| `getFormatCapabilities()`, `SUPPORTED_INPUT_FORMATS`, `SUPPORTED_OUTPUT_FORMATS` | Discover which formats can be read or written and which optional package each needs. |
| `PRESETS`, `COLOR_SCHEMES`, `FONT_FAMILIES` | Built-in styles. |

Options for `formatFile` and `formatContent`:

| Option | Meaning |
| --- | --- |
| `preset` | `"formal"` (default) or `"friendly"`, or a custom `Template`. |
| `colorScheme` | A built-in name or a custom `ColorScheme` (`#rrggbb` colors). |
| `fontFamily` | One of `FONT_FAMILIES`, or any name made of letters, digits, spaces, commas, apostrophes, and hyphens. |
| `removeHiddenCharacters` | Remove invisible/control characters from extracted text. Off by default. |
| `resourceLimits` | See [Safety limits](#safety-limits). |
| `pdfFonts` | Optional regular and bold TTF/OTF file paths to embed in PDF output. |

```ts
const pdf = await formatContent(bytes, ".docx", ".pdf", {
  preset: { name: "custom", fontFamily: "Times New Roman", fontSizePt: 12, headingSizePt: 18, colorScheme: "custom" },
  colorScheme: { name: "custom", text: "#111111", heading: "#17365d", accent: "#345f8c" },
});
```

### Presets and colors

| Preset | Font | Size | Default color scheme |
| --- | --- | ---: | --- |
| `formal` | Times New Roman | 11 pt | `navy` |
| `friendly` | Arial | 11 pt | `teal` |

Built-in color schemes are `navy`, `teal`, and 100 generated palettes, `spectrum-001` through `spectrum-100`, identical to the Python package. The library does not bundle font files. By default, PDF output uses PDF's built-in Helvetica or Times fonts and replaces characters outside Windows-1252 with `?`. To embed a Unicode-capable font and preserve characters it supports, pass font file paths:

```ts
const pdf = await formatContent(text, ".md", ".pdf", {
  pdfFonts: {
    regular: "/path/to/NotoSans-Regular.ttf",
    bold: "/path/to/NotoSans-Bold.ttf",
  },
});
```

`pdfFonts.regular` is required when the option is used; `bold` is optional and
defaults to the regular file. Conversion rejects a nonexistent font path when
that face is used (`ENOENT`). Embedding does not provide fallback for missing
glyphs: for example, text with CJK characters does not round-trip when embedded
with Liberation Sans. Check coverage in each face and verify the resulting PDF
in your target viewer if visual fidelity matters. Neither embedding nor glyph
coverage guarantees Arabic or Indic shaping, bidirectional layout, or emoji
presentation. RTL text remains in logical Unicode order in Markdown, HTML, and
DOCX output.

Font files are not included with this package. The recipient does not need an
installed copy of the embedded font, but you must have permission to embed it
and distribute the resulting PDF. Check the font license and any embedding
restrictions, including requirements for subsetting or notices.

### OKLCH palettes

```ts
import { OklchColor, OklchPalette, formatContent } from "@niktifin42/api-format-fix";

const ink = new OklchColor(0.25, 0.02, 250);
const teal = new OklchColor(0.7, 0.1, 180);
const palette = new OklchPalette("custom", ink, teal, teal);
const modified = palette.withChanges({ heading: new OklchColor(0.5, 0.1, 30) });
const harmonized = modified.harmonize(30, 0.5);
const html = await formatContent("# Hello", ".md", ".html", { colorScheme: harmonized });
const srgb = palette.toColorScheme(); // does not change palette
```

Lightness is in `[0, 1]`, chroma is nonnegative, and hue is a finite number
of degrees. Out-of-gamut colors are mapped to sRGB by reducing chroma at fixed
lightness and hue. Original values remain in the palette, not in the output.
`harmonize(referenceHue, strength)` returns a new palette with chromatic roles
moved toward the reference by a fraction in `[0, 1]` along the shortest hue arc;
opposite hues move clockwise. Neutral colors, lightness, and chroma are preserved.
HTML uses all palette roles; DOCX and PDF use text, heading, accent, and background.
Non-white DOCX/PDF backgrounds now apply by default, including for existing
hex schemes. DOCX viewers may not display or print background colors. Markdown
and CV remain unstyled. DOCX/PDF now render nonempty single-line `**strong**`
spans as bold accent-colored text instead of retaining the delimiters; unmatched
delimiters remain literal. Check contrast after harmonization and mapping;
alpha and ICC profiles are not supported. The CLI
continues to accept named schemes only.

### Errors

All library errors extend `ApiFormatFixError`: `DocumentParseError` (malformed or encrypted input), `ResourceLimitError`, `UnsupportedFormatError`, `InvalidOptionError`, and `MissingDependencyError`. Passing the wrong input type throws a `TypeError`. See the repository's [cross-platform error mapping](../README.md#errors) for the matching Python and Kotlin exception types.

## Safety limits

Document input is untrusted. Text is escaped before it is written to HTML, DOCX XML, or PDF, and extracted text is scanned for invisible characters (bidirectional controls, zero-width characters, unusual whitespace). Findings are emitted as a Node.js `HiddenCharacterWarning` and returned by `inspectFile`/`inspectDocument`; text is only changed when you pass `removeHiddenCharacters`.

When converting non-Markdown input to Markdown, markup punctuation in text blocks is backslash-escaped. Markdown and CV input retain their existing markup.

```ts
await formatFile("input.pdf", "output.html", {
  resourceLimits: { maxInputBytes: 20_000_000, maxPdfPages: 200, maxTextChars: 2_000_000, maxDecompressedBytes: 40_000_000, maxTotalDecompressedBytes: 80_000_000 },
});
```

All configurable limits are unset by default. `maxTextChars` counts Unicode code points, `maxInputBytes` counts UTF-8 bytes for string input, `maxDecompressedBytes` bounds each XML part read independently (`word/document.xml`, `word/styles.xml`, and `word/numbering.xml` in DOCX, or `content.xml` in ODT), and `maxTotalDecompressedBytes` bounds the declared decompressed size of all ZIP entries in a DOCX or ODT archive. ZIP archives with more than 10,000 entries, a central directory larger than 16 MiB, or any entry compressed at a ratio above 900:1 are rejected with `ResourceLimitError`. XML nested deeper than 256 levels (DOCX/ODT), HTML nested deeper than 512 elements, and RTF nested deeper than 256 groups or with control words longer than 32 characters are rejected. Deeper markup can make parser work quadratic. Limits are not a parser sandbox: PDF parsing in particular is not bounded in memory or time, and page/text limits are checked only after the PDF parser opens the file. Isolate processing of hostile PDFs with OS-level process limits; see [the security notes](../docs/SECURITY.md). The library uses the paths you give it, so constrain untrusted paths before calling. This is a review aid, not malware detection.

## Differences from the Python package

The formats, presets, palettes, safety scan, and error behavior match the Python package. Markdown, reStructuredText, TeX, and well-formed HTML are parsed identically, and the Markdown and HTML renderers produce byte-identical output. Deliberate differences:

- The API is asynchronous and uses `camelCase` names and an options object.
- DOCX and ODT are read and DOCX is written without extra packages; only PDF needs optional packages (`pdfkit` to write, `pdfjs-dist` to read).
- HTML is tokenized by `htmlparser2`, so `<br>` is always a single line break and malformed nesting follows HTML5 implied-close rules.
- RTF `\par` behavior merges consecutive paragraphs as in Python. Unknown declared code pages fall back to Windows-1252, including deterministic decoding of bytes 0x80-0x9F across Node/ICU versions.
- DOCX numbering definitions preserve ordered versus bulleted list type; separate numbering instances are represented in HTML, DOCX, and PDF output and by explicit numeric markers in Markdown. Nested list levels are flattened. Text inside DOCX tables is extracted as separate paragraphs, and separate ordered lists in DOCX output retain their start value (defaulting to 1).
- Characters XML or the built-in PDF fonts cannot represent are replaced (`U+FFFD` in DOCX, `?` in PDF).
- `maxDecompressedBytes` applies to the XML parts the Node.js reader selects. Python checks all XML and relationship parts. Both support a separate total archive limit.

## Development

Use Node.js 22.18 or later to work on the package. The test runner executes
TypeScript source directly and relies on type stripping being enabled by default.

```shell
npm ci
npm run typecheck
npm test
npm run build
```

The `prepack` hook rebuilds `dist` before packaging. Maintainers should follow
the [npm release checklist](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/blob/main/CONTRIBUTING.md#npm-release-checklist)
to inspect the tarball and, for an approved hosted CI release, verify provenance.

## License

BSD 3-Clause. See [LICENSE](LICENSE).
