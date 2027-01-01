# Migrating conversion error handling for Objective E

**Status:** LFSDC 0.3.0 includes Objective E's new Python exception classes.
The `v0.2.0` tag and the Objective G base (`ce9da9c`) do not contain the new
Python or Android exception classes. For Android, confirm that your pinned
source revision includes them before using the new names.

## Python (`LFSDC`, imported as `api_format_fix`)

| Condition | Current base | With Objective E |
| --- | --- | --- |
| Unsupported input/output or unsupported conversion entry point | `ValueError` | `UnsupportedFormatError` (`ValueError`) |
| Invalid conversion styling or limit configuration | `ValueError` | `InvalidOptionError` (`ValueError`) |
| Required optional format library missing | `ImportError` | `MissingDependencyError` (`ImportError`) |
| Library-reported document parse failure | `DocumentParseError` (`ValueError`) | Same name and parent |
| Resource limit exceeded | `ResourceLimitError` (`ValueError`) | Same name and parent |

Objective E also makes those five types subclasses of `ApiFormatFixError`.
Existing `except ValueError` and `except ImportError` handlers still catch
the corresponding cases, so keep them while supporting both versions.
After upgrading, catch a specific exception first if it needs special handling:

```python
from api_format_fix import ApiFormatFixError, MissingDependencyError, format_content

try:
    pdf = format_content("# Report", "md", "pdf")
except MissingDependencyError:
    print("Install LFSDC[pdf] to make PDF output available.")
except ApiFormatFixError as exc:
    print(f"Conversion failed: {exc}")
```

A library-error handler is not a catch-all. Keep separate handling for
filesystem `OSError` failures and invalid input argument types (`TypeError`).

`render_document` is text-only. Requesting DOCX or PDF raises
`UnsupportedFormatError`; use `format_content` for bytes or `format_file`
for a destination path. DOCX input does not require a numbering part.
Missing required package entries raise `DocumentParseError` instead of a
raw `KeyError`.

## npm (`@niktifin42/api-format-fix`)

The `v0.2.0` public API already exports `ApiFormatFixError`,
`UnsupportedFormatError`, `InvalidOptionError`, `MissingDependencyError`,
`DocumentParseError`, and `ResourceLimitError`. Objective E does not introduce
new npm error types. It changes the wording of invalid-limit diagnostics, so
branch on `instanceof`, not message text. `MissingDependencyError.packageName`
identifies the optional dependency. Keep separate handling for native errors
such as filesystem failures and `TypeError`.

## Cross-platform contract audit

The repository's error and resource-limit documentation matches the implemented
cross-platform contracts as of the checked revision:

- Python uses `snake_case` fields and raises `InvalidOptionError` for
  non-positive or non-integer limits. npm uses `camelCase` fields and raises
  `InvalidOptionError`; Android uses `camelCase` fields and raises
  `InvalidOptionException`. Unset fields leave built-in safeguards active.
- `maxInputBytes`/`max_input_bytes` are measured in bytes, with UTF-8 byte
  size for string input. `maxTextChars`/`max_text_chars` count Unicode code
  points. `maxPdfPages`/`max_pdf_pages` count PDF pages.
- `maxDecompressedBytes`/`max_decompressed_bytes` applies independently to
  each supported XML archive part. `maxTotalDecompressedBytes`/
  `max_total_decompressed_bytes` applies to the sum of decompressed ZIP entries.
  Android currently applies these archive limits to DOCX only.
- Unsupported formats, invalid options, parse failures, and exceeded resource
  limits retain their platform-specific categories documented above. Branch on
  error types rather than diagnostic text. Native filesystem and argument
  failures remain separate where the implementation exposes them.
- PDF page and extracted-text limits are checked after the PDF library opens or
  extracts the document; they do not bound initial parser memory or CPU.
  ZIP entry-count, central-directory, compression-ratio, markup-depth, and
  parser-specific safeguards are defense-in-depth, not parser sandboxes.

Reproducible evidence is in Python's `test_renderer.py`, npm's
`archive.test.ts`, `formats.test.ts`, and `renderer.test.ts`, and Android's
`ApiFormatFixTest.kt`, `CrossPlatformContractTest.kt`, and
`ObjectiveWContractTest.kt`. Those suites cover exact boundaries, malformed
documents, and platform-specific failure categories. The audit found no
documented behavior change to propose: retain the existing exceptions, option
names, units, and PDF-stage limitations.

## Android (`com.niktifin47.apiformatfix`)

| Condition | Current base | With Objective E |
| --- | --- | --- |
| Unsupported input/output for the chosen operation | `IllegalArgumentException` | `UnsupportedFormatException` |
| Invalid styling options or resource-limit configuration | `IllegalArgumentException` | `InvalidOptionException` |
| Library-reported document parse failure | `DocumentParseException` | Unchanged |
| Resource limit exceeded | `ResourceLimitException` | Unchanged |

Both new types extend `IllegalArgumentException`, so existing broad handlers
still work. Once the app uses a revision with Objective E, put specific
handlers first, for example:

```kotlin
import com.niktifin47.apiformatfix.ApiFormatFix
import com.niktifin47.apiformatfix.UnsupportedFormatException

val html = try {
    ApiFormatFix.formatText("# Report", inputFormat, "html")
} catch (e: UnsupportedFormatException) {
    null // Ask the caller to select a supported input format.
}
```

Android's PDF dependency is resolved by Gradle, so there is no equivalent
runtime missing-optional-library exception to migrate.

Android DOCX input now rejects prematurely ended document or numbering XML and
inconsistent ZIP directory or entry metadata with `DocumentParseException`.
Some earlier revisions accepted these malformed inputs and returned partial
text. ZIP entry names and parser messages are omitted from public error
summaries; underlying causes can still contain document data.

Android DOCX heading styles with an overflowing numeric level now raise
`DocumentParseException` with the original `NumberFormatException` as cause.
Representable levels retain the existing 1-6 clamp; non-heading styles remain
paragraphs. Resource-limit and unsupported-format errors are not reclassified.

DOCX output rejects text containing XML 1.0-forbidden characters, including
unpaired UTF-16 surrogates, with `DocumentParseException` rather than emitting
invalid XML or silently encoding a surrogate as `?`. The error identifies the
code point, not document contents. Valid Unicode is preserved. Explicit
`removeHiddenCharacters = true` runs on parsed block text before validation and
preserves list numbering metadata; characters that cleanup does not remove
(such as U+FFFE/U+FFFF) still fail. Other output formats keep their existing
character policies.
