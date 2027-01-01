# Generated public API reference

The public entry points are Python's `api_format_fix`, npm's
`@niktifin42/api-format-fix`, and Android's `com.niktifin47.apiformatfix`.
The references below are generated from source signatures and documentation
comments, rather than maintained as a separate list of signatures.

| Platform | Local reference to open | CI artifact |
| --- | --- | --- |
| Python | `reports/api-reference/api_format_fix.html` | `quality-reports` |
| npm | `npm package/dist/index.d.ts` and its re-export targets | `npm-node-22-reports` or `npm-node-24-reports` |
| Android | `mobile development support/android/build/dokka/html/index.html` | `android-reports` |

On an Actions CI run, download the relevant artifact from the run summary.
References describe that run's checkout, not necessarily a published release.

## Public contract inventory

- **Python:** `api_format_fix.__all__` in
  [`src/api_format_fix/__init__.py`](../Linux_MacOs_Windows%20support/src/api_format_fix/__init__.py)
  is the authoritative runtime export list. The conversion, parsing,
  capability, inspection, and security entry points are functions; model and
  error classes are part of the same public module.
- **npm:** [`src/index.ts`](../npm%20package/src/index.ts) is the authoritative
  runtime and type export surface. The package export map exposes only `.`
  and `./package.json`; files below `dist/` are not supported import paths.
- **Android:** `ApiFormatFix` public methods, the `FormatCapability`,
  `FormatTemplate`, and `ResourceLimits` models, and the typed exceptions are
  documented by Dokka from
  [`ApiFormatFix.kt`](../mobile%20development%20support/android/src/main/kotlin/com/niktifin47/apiformatfix/ApiFormatFix.kt).

The capability APIs describe actual normalized extensions, read/write support,
and format-specific optional dependencies where that platform has them.
Platform differences remain explicit: Android does not claim every npm text
input format, and the Android consumer dependency graph is not an npm optional
peer system.

## Errors and limits

Python and npm library-defined conversion errors extend `ApiFormatFixError`.
Python's parse, resource, unsupported-format, and invalid-option errors also
inherit `ValueError`; `MissingDependencyError` also inherits `ImportError`.
This hierarchy does not guarantee that native argument, filesystem, or runtime
errors are wrapped: callers can still receive Python `TypeError`, `ValueError`,
or `OSError`, and npm can still receive native JavaScript type or filesystem
errors. Malformed text input remains covered by the strict typed UTF-8
contract described below. Android's library conversion errors inherit
`IllegalArgumentException`, and parse errors retain their underlying cause.
Android DOCX XML and ZIP error summaries omit parser messages, but underlying
causes and stack traces can still contain document data; do not expose them to
untrusted users.

Android `formatFile` can also raise `IOException` for file operations. Its
destination replacement and buffering limitations are described in the
[Android integration guide](ANDROID_INTEGRATION.md#file-conversion).

Resource-limit fields are positive integers when set. Unset fields retain
built-in safeguards. `maxInputBytes` counts UTF-8 bytes for string input, while
`maxTextChars` counts Unicode code points rather than UTF-16 code units.
Malformed text input is decoded strictly as UTF-8 and reports the first invalid
byte offset with format context. Python and npm preserve this in a typed parse
error; Android now does the same with `DocumentParseException`.

Optional npm PDF peers and Python format extras are lazy-loaded. A package
import, capability query, or conversion between formats that do not need those
dependencies must still work when the optional packages are absent. A missing
required package must produce the corresponding actionable dependency error.

## Cross-platform conversion contract

The [shared contract vectors](../test-fixtures/cross-platform-contract.json)
exercise Python, npm, and Android through their public conversion APIs.
Compare semantic output, not DOCX/PDF bytes or HTML styling.

| Area | Shared behavior |
| --- | --- |
| Text input | On the sampled Markdown and plain-text inputs, strings and UTF-8 bytes produce the same Markdown. CRLF, LF, and CR line endings work in the same document without losing supplementary characters or combining marks. |
| Structure | Recognized headings and adjacent list types stay separate; a new ordered group after a heading restarts at 1. Android table-driven checks cover heading/list/paragraph transitions, LF/CRLF/CR terminal newlines, heading closing hashes, unordered delimiters, ordered `.`/`)` markers, and overflow beyond six heading levels. Existing DOCX numbering tests also cover explicit start overrides. |
| DOCX body text | The [shared XML sample](../test-fixtures/docx-whitespace.xml) keeps run tabs, text/carriage-return breaks, and body text on both sides of a text box. Text-box contents, tab stops, page-break markers, and deleted revision text are omitted. |
| Failures and limits | Malformed UTF-8 and invalid DOCX containers are typed parse errors with format context; UTF-8 diagnostics include a byte offset. Error class names and lower-level diagnostic details can differ. The exact byte and code-point limits, error precedence, and empty-input behavior are also covered by existing platform tests. |
| Hidden characters | Inspection reports the code point and zero-based block and code-point offsets. Conversion preserves the text by default; opt-in cleanup removes the sampled zero-width space, normalizes the nonbreaking space, and preserves the emoji joiner. Cleanup preserves DOCX list boundaries and explicit starting numbers. Warning delivery and Unicode character names are not shared assertions. |
| Output safety | HTML renderers escape extracted text. Existing platform tests cover escaping without requiring identical HTML across renderers. |

Capabilities remain platform-specific: Android does not read HTML, RTF, ODT,
reStructuredText, or TeX. Run the RTF vectors on Python and npm only. The
[conversion fidelity matrix](../README.md#conversion-fidelity-matrix) also
documents layout and glyph limits. A difference outside the shared contract is
not by itself a regression.

## Compatibility and deprecation policy

Within an established major version, preserve public names, package subpaths,
parameter names and defaults, overload behavior, capability values, error
categories, documented resource-limit units, and supported normalized format
extensions unless a change is a backwards-compatible extension. Additive
exports and optional parameters are compatible only when existing calls and
runtime behavior remain unchanged.

Deprecations must ship in a tagged release with an API-reference or README
notice, a migration example, and a replacement where one exists. Keep the
deprecated behavior working for at least one subsequent stable minor release.
Removal, a changed public default, changed exception inheritance, changed
limit units, or a removed export requires a major-version decision and focused
consumer regression coverage before release.

## Build locally

Run each block from a fresh shell at the root of the checkout.

**Python** — pydoc reads the package's exported functions, type annotations,
and docstrings. No format extras are needed.

```sh
python -m pip install -e "./Linux_MacOs_Windows support"
mkdir -p reports/api-reference
cd reports/api-reference
python -m pydoc -w api_format_fix
```

**npm** — TypeScript emits `.d.ts` files with the same types and TSDoc shown by
editors. Start at `dist/index.d.ts`; a declaration file under `dist/` is not
a supported import path unless the package export map exposes it.

```sh
cd "npm package"
npm ci
npm run build
```

**Android** — Dokka renders KDoc and Kotlin signatures into an HTML reference.
Use the [Android integration prerequisites](ANDROID_INTEGRATION.md).

```sh
cd "mobile development support"
./gradlew :android:dokkaGenerate
```

Use `.\gradlew.bat` on Windows PowerShell. References are build outputs; do not
commit them. To see the APIs in use, run the [examples](EXAMPLES.md).

## Consumer checks

Python release installation verification must consume the built wheel and
source archive in separate clean virtual environments. It checks the installed
module path, version, public conversion, capability discovery, and CLI entry
point. npm's package contract test packs and installs the tarball in a clean
temporary consumer, checks the root runtime export list, performs a conversion,
and runs the installed CLI. The Android consumer build remains a local module
integration check until a separately reviewed Maven artifact exists.

## Objective P evidence

| Task | Verified contract |
| --- | --- |
| P01 | Python's `__all__` and public parameter lists, npm's root runtime exports, and Android's Dokka source surface are inventoried. |
| P02 | Python, npm, and Android tests cover error-family inheritance; native I/O and type errors remain distinct on npm. |
| P03 | Unsupported extensions and absent Python/npm format dependencies produce typed, actionable failures. Android unsupported formats use a typed exception. |
| P04 | Invalid presets, colors, fonts, styles, and resource limits retain explicit option errors without changing defaults. |
| P05 | Each shared resource-limit field accepts the positive boundary of `1` and rejects nonpositive, fractional, `NaN`, and wrong-type values where the platform language permits them. |
| P06 | Input limits count UTF-8 bytes and extracted-text limits count Unicode code points. Exact-boundary tests exist on all platforms. |
| P07 | Malformed UTF-8 reports format context and a byte offset. Android now wraps `CharacterCodingException` in `DocumentParseException` instead of exposing the raw decoder exception. |
| P08 | Shared capability fixtures cover the supported read/write matrix; conversion and optional-dependency tests exercise the advertised operations. |
| P09 | Fresh-process tests block PDF packages and verify Python/npm core operations still load and run; Android has no equivalent optional peers. |
| P10 | Python installs wheel and source archive consumers independently; npm packs, installs, imports, converts, and runs the CLI from a clean consumer. |
| P11 | The compatibility and deprecation policy above governs public exports, signatures, defaults, errors, units, and removal. |
| P12 | The Android malformed-UTF-8 behavior was a confirmed consumer-contract defect; the failure was captured by a focused regression assertion while preserving a typed cause. |
