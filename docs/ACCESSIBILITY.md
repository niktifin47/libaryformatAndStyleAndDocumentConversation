# Accessibility of generated documents

The toolkit rebuilds documents from extracted text and supported structure. It
does not check accessibility automatically or guarantee WCAG or PDF/UA
conformance. This is the evidence record for Objective N (N01–N12); it does not
change the renderers, palettes, or public APIs.

## Evaluation checklist (N01)

- Check the heading levels and their order in the HTML accessibility tree and
  the DOCX heading navigation. Include a deliberately skipped heading level.
- Check bullets, numbered groups, and restarts, including structure lost during
  conversion from a nested source. Verify language metadata separately from
  the language of the extracted text.
- Measure body, heading, accent, and inline-code contrast against the
  background they actually render on. Repeat with print backgrounds enabled
  and disabled. Use 4.5:1 for normal text and 3:1 only when the rendered text
  qualifies as large under
  [WCAG 2.2 criterion 1.4.3](https://www.w3.org/TR/WCAG22/#contrast-minimum).
- Open generated DOCX in more than one viewer engine. Check its outline, list
  markers, and restart behavior against both the source and OOXML.
- Extract PDF text across page boundaries. Separately inspect the tag tree,
  language, and reading order with assistive technology before relying on
  accessibility. Successful copy/paste or extraction is not a tag check.

To reproduce the core probes, install the Python package with its `docx` and
`pdf` extras, or use the checkout sources with those extras installed:

```text
python docs/examples/audit_accessibility.py audit-output
```

The [probe](examples/audit_accessibility.py) generates HTML, DOCX and PDF
samples and prints the contrast, language, DOCX styles, PDF extraction order,
and catalog results. Measurements below used Python 3.14, python-docx 1.2,
ReportLab 5.1 and pypdf 7.0. Chromium and the two DOCX engines were checked
separately as described below. npm and Android are noted where source review
or existing tests establish the same boundary, not as additional viewer runs.

## HTML heading, list, and language results (N02–N04)

- Chromium 159 exposed headings at levels 1, 2 and 4, in source order. The
  renderer preserves the gap rather than choosing an outline for the author.
  Supply a logical heading hierarchy before conversion; review the resulting
  outline, particularly after extracting text from another format.
- The same sample had three native lists and five list items in Chromium's
  accessibility tree. Inspect `structure.html` for the `ul`, two `ol`s, and
  their `li` children. Markdown `3.` and `4.` became `1.` and `2.`; the
  Markdown reader recognizes ordered markers but does not store their values.
  The existing DOCX numbering test covers a *different* path that does retain
  [explicit starts and restarts](../Linux_MacOs_Windows%20support/tests/test_renderer.py).
  A nested HTML input became a paragraph (`Outer Inner`): HTML input is text
  extraction, not a way to round-trip list markup. DOCX nested numbering is
  flattened. Do not infer input fidelity from the presence of output list tags.
- All three HTML writers emit `<html lang="en">`. A French HTML source declared
  `lang="fr"` and kept its French text but not its language declaration in the
  Python probe. npm's HTML reader likewise does not transfer language
  attributes; Android cannot read HTML. Set the correct document language and
  mark passages in another language in the output you publish. Do not rely on
  DOCX viewer locale defaults or assume language metadata survives conversion.

## Palette and print results (N05–N07)

The probe linearizes each emitted 8-bit sRGB channel, then calculates the WCAG
relative-luminance ratio. Threshold comparisons use unrounded ratios.

| Sample | Body | Heading | Accent |
| --- | ---: | ---: | ---: |
| Minimum among all 102 Python built-ins against their white backgrounds | 13.16 (`teal`) | 4.97 (`spectrum-018`) | 3.02 (`teal`) |
| Custom OKLCH example, no harmonization | 16.06 | 6.29 | 2.54 |
| Same palette, hue 30°, strength 0.5 | 16.04 | 6.29 | 2.64 |
| Same palette, hue 30°, strength 1 | 16.09 | 6.29 | 2.79 |
| Light-on-dark sample against `#111111` | 18.88 | 16.28 | 13.90 |
| Same foregrounds on white if a viewer removes the dark background and leaves the text unchanged | 1.00 | 1.16 | 1.36 |

`teal` was the only built-in with a role below 4.5:1. Its `#ef6c57`
accent is used on ordinary-sized bold text, which does not automatically
qualify for the large-text exception. The custom accent remains below even
3:1 at every sampled strength: hue harmonization isn't a contrast correction.

In Chromium 159, print `structure.html` to PDF with Background graphics
on and off. With it on, the dark background is painted, but white inline
code is only **1.10:1** against the fixed `#f3f4f6` code background
(also present on screen). With backgrounds off, the dark page fill disappears
and Chromium recolors text. Inspection of the PDF color operators found
`#ababab` body, `#9a9a9a` headings, and `#898989` accent, at **2.30:1**,
**2.81:1**, and **3.50:1** on white respectively. Automatic recoloring did not
make the sample comfortably readable. This is one browser's result, not a
prediction for every printer, viewer, or forced-colors mode. Prefer a
white-background scheme with dark foregrounds for print and validate the print
preview, including inline code.

## DOCX viewer comparison (N08)

Python generated `Heading 1`, `Heading 2`, `Heading 4`, `List Bullet`, and
`List Number` styles. The second ordered group uses a different numbering ID
but has no explicit start override for `1`. The existing
[DOCX round-trip test](../Linux_MacOs_Windows%20support/tests/test_docx_roundtrip.py)
checks generated structure through the toolkit reader; it does not stand in for
an external viewer.

Open `structure.docx` in LibreOffice Writer 26.8.4.1 and ONLYOFFICE Desktop
Editors 10.0.0, or use their bundled rendering engines to export it to PDF
and inspect the outline, text, and tags. Both headless exports showed the same
three headings in their outlines, rendered both bullets and the first group's
`1.` and `2.`, but displayed the restarted group as **`3. Restarted`**.
LibreOffice's tag tree contained headings and lists; ONLYOFFICE's outline
survived but its tag tree contained only a document node. Assistive speech
output and Microsoft Word were not tested. If exact numbering matters, check
the delivery viewer; prepare an explicit restart there or correct the final
document before distributing it.

## PDF extraction and tagged export (N09–N10)

The native Python PDF sample extracted all 131 expected text markers in order
across six pages, including headings, list markers, and the final text. Its
catalog had no `/StructTreeRoot`, `/MarkInfo`, or `/Lang`. This checks a
single-column sample with supported characters; it does not establish
screen-reader order, support for arbitrary scripts, or source layout fidelity.
See the existing [PDF Unicode fallback tests](../Linux_MacOs_Windows%20support/tests/test_pdf_unicode_fallback.py).

Tagged output is feasible through a different export path. Chromium printing
the generated HTML produced `/Lang`, `/MarkInfo`, a structure tree with heading
and list tags, and the expected numbering restart. The comparable LibreOffice
DOCX export also produced heading/list tags, but continued the numbering at
`3.` and used `ar-SA` for the PDF's `/Lang` in this run. Chromium's print
contrast findings still apply. Neither alternate export proves PDF/UA
conformance or preserves the native PDF's layout, metadata, pagination and
font behavior. Keep the existing default. Consider a separate, opt-in tagged
output design only after checking language, tag semantics, reading order,
extraction, layout, and optional dependency behavior with representative
samples, an accessibility validator, and assistive technology.

## Caller responsibilities and follow-up priorities (N11–N12)

1. **Fix contrast first.** Consider opt-in print-safe colors and an
   explicit contrast check for the rendered foreground/background pairs,
   including inline code. Use the `teal` accent, a harmonized custom palette,
   and background-on/off print examples as regression inputs. Do not
   silently recolor an existing palette.
2. **Make language and list restarts explicit.** Consider an HTML language API
   that keeps the current default for existing callers, and verify explicit
   DOCX restarts in both viewer engines before changing numbering. Test
   non-English input, escaped attributes, and independent ordered groups.
   Preserve author heading levels rather than automatically rewriting them.
3. **Treat tagged PDF as a separate project.** Keep the multi-page extraction
   probe and add checks for structure, language, glyph fidelity, and continuity
   across pages if a tagged writer is pursued. Do not advertise tag presence as
   accessibility certification.

Before delivery, review the final document in the target viewer, supply any
missing language, semantics or image alternatives yourself, and test contrast
and screen-reader navigation. No renderer change is part of this evaluation.
