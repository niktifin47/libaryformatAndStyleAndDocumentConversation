# Changelog

## 0.4.0 - 2026-12-31
### Added
- Coordinated release approval, recovery, and validation guardrails are now documented as the release baseline for owner-approved Maven Central and PyPI publication.

## 0.3.0 - 2026-12-09
### Added
- Python and Node CLI features including JSON errors, stdin/stdout conversion, batch processing, custom style files, and theme previews.
- Document conversion and developer API improvements across Python, Node, and Android, including typed conversion errors and additional resource limits.
- Objective D archive compression-ratio and XML/HTML/RTF nesting safeguards, shared hostile-input fixtures, and parser timing/fuzz regressions.
- PDF resource measurement tooling and process-isolation guidance. Hostile-PDF worst-case profiling remains open.
- Output fidelity and Unicode rendering (Objective F): optional embedded TTF/OTF fonts for npm PDF output (`pdfFonts`), shared PDF Unicode, RTL, combining-mark/ZWJ, and background/accent regression fixtures across Python, npm, and Android, golden HTML escaping snapshots, and a README conversion fidelity matrix.

### Fixed
- Cross-version PDF glyph regression assertions and deterministic Windows-1252 RTF fallback decoding for Node/ICU compatibility.
- Android PDF output substitutes `?` for glyphs the built-in font cannot encode instead of throwing `IllegalArgumentException`.
- Simple DOCX table cells are extracted as paragraphs in row order; DOCX heading/list styles and font family, size, and color round-trip.
- Markdown output escapes markup characters from non-Markdown input.

## 0.2.0 - 2026-12-04
### Added
- Immutable OKLCH palettes and sRGB export for Python, Node, and Android, with shared vectors and per-platform coverage gates.
- Immutable shortest-arc palette harmonization and accent-colored strong text in DOCX/PDF across all three libraries.

### Fixed
- DOCX/PDF exports now apply a custom non-white palette background to document pages by default.

## 0.1.2
### Added
- Python CLI `--version` and `--diagnostics` (JSON runtime/format/optional-dependency report).
- `api_format_fix.__version__` and dynamic version sourcing from package metadata attribute.
- Android `ApiFormatFix.getFormatCapabilities()` and `FormatCapability` API with tests and README docs.
- `docs/ROADMAP.md` outlining 10 development stages and current blockers.
- Native TypeScript package `@niktifin42/api-format-fix` in `npm/` for Node.js: all Python input/output formats, presets, palettes, hidden-character scan, and resource limits through an async API and an `api-format-fix` command. PDF uses the optional `pdfkit` and `pdfjs-dist` packages. CI checks it on Node.js 22 and 24, and CodeQL now analyzes JavaScript/TypeScript.

### Fixed
- RTF input decoding honors declared ANSI code pages for hex escapes in grouped content.
- RTF decoding now falls back for unknown/malformed legacy code pages and normalizes third-party parser failures.
- Regression coverage for DOCX split-run text and HTML escaping behavior.
