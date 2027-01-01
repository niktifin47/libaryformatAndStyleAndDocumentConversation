# Proposed objectives I-T

This roadmap records twelve approved planning objectives, each with twelve
milestones. The milestones are investigation or implementation candidates,
not claims that every behavior is defective. Objectives E-H have been
reported complete; the evidence review below samples their merged code. The
PDF investigation in
[#92](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/92)
and its parent [#82](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/82)
are closed. The representative-device investigation #191 was closed as not
planned; related device evidence remains outstanding in #375 and #376.

Priorities indicate relative consumer impact: P1 is recommended before P2.
Within each objective, establish evidence before proposing a behavior change.
Do not introduce a breaking change without separate approval.

## Shared completion criteria

- For investigations, record the scope, reproducible evidence, limitations,
  and a decision. Create implementation work only when evidence warrants it.
- For implementation, preserve established behavior unless an intentional
  change is approved; cover normal, boundary, and failure cases with focused
  tests and update directly affected documentation.
- Run `python -m ruff check .`, `python -m pytest`, and `python -m build` in
  `Linux_MacOs_Windows support`. For npm changes also run `npm ci`,
  `npm run typecheck`, `npm test`, and `npm run build` in `npm package`.
  For Android changes run `:android:testDebugUnitTest`, `:android:assembleDebug`,
  and `:android:lintDebug` in `mobile development support`.
- Do not publish private document contents, secrets, or unsafe sample files.
  Treat parser limits as guardrails, not a sandbox.

## Objective I: PDF resource safety (P1)

PDF page and text limits apply after parser startup. Synthetic measurements
do not establish hostile-input bounds; build on the closed #92 investigation
without treating it as proof of physical-device behavior.

1. Define safe, reproducible measurement scope for #92.
2. Select legally shareable complex PDF samples.
3. Record sample characteristics without document contents.
4. Measure Python wall time and peak process memory.
5. Measure Node wall time and peak process memory.
6. Measure Android PDF loading on representative devices.
7. Test oversized page counts and object graphs in isolation.
8. Test compressed streams and image-heavy samples in isolation.
9. Record timeout and memory-limit outcomes.
10. Compare configured limits with observed parser behavior.
11. Document reproducibility, caveats, and safe isolation.
12. Propose targeted fixes only for measured problems; reconcile #92 and #82 afterward.

## Objective J: Archive and legacy-input resilience (P1)

ZIP, XML, HTML, and RTF guards and basic fuzz tests already exist. Build on
the existing Objective D safeguards rather than recreating them.

1. Inventory existing hostile fixtures and coverage gaps.
2. Add ZIP boundary cases immediately below and above limits.
3. Check malformed ZIP metadata and truncated entries.
4. Check duplicate archive entries and document the outcome.
5. Check XML depth boundaries for supported package parts.
6. Check malformed XML and premature end-of-file handling.
7. Check DOCX numbering and styles part limits independently.
8. Check ODT whitespace and nested content under limits.
9. Add RTF escaped-brace and nested-destination cases.
10. Add RTF Unicode and code-page transition cases.
11. Check HTML depth boundaries and malformed nesting.
12. Record cross-platform differences and file only reproducible regressions.

## Objective K: Cross-platform contract confidence (P1)

The three implementations are independently maintained, while the shared
contract fixture contains a small set of conversions.

1. Define which behavior must match and which is platform-specific.
2. Expand shared UTF-8 and newline cases.
3. Add headings and adjacent list cases.
4. Add ordered-list restart cases.
5. Add shared DOCX tabs and line-break cases.
6. Add malformed-input error-category cases.
7. Add resource-limit boundary cases.
8. Add empty-document and empty-block cases.
9. Add hidden-character inspection and opt-in cleanup cases.
10. Add HTML escaping cases for platforms that write HTML.
11. Verify documented unsupported formats remain gated.
12. Document intentional differences and run fixtures on each applicable platform.

## Objective L: Text extraction fidelity (P2)

The fidelity matrix already documents table-cell extraction, flattened lists,
and omitted images. These tasks examine remaining boundaries and do not
promise layout preservation.

1. Establish representative, redistributable fixtures.
2. Verify DOCX nested-list flattening order.
3. Verify list restarts around intervening paragraphs.
4. Verify table-cell order with empty cells.
5. Investigate nested tables and document actual behavior.
6. Verify headers, footers, and footnotes against the stated scope.
7. Verify tracked insertion/deletion handling.
8. Verify hyperlinks' visible text and destinations separately.
9. Verify ODT tabs, spaces, and paragraph order.
10. Verify RTF Unicode escapes and fallback text.
11. Verify PDF text ordering on multi-column samples.
12. Update the fidelity matrix and propose only justified, compatible fixes.

## Objective M: International text and PDF fonts (P2)

npm already supports caller-provided PDF fonts. Python and Android have
documented built-in-font limitations; do not duplicate closed #115 or #118.

1. Define expected text versus visual fidelity by output format.
2. Test combining marks across text, HTML, and DOCX.
3. Test emoji sequences and variation selectors.
4. Test mixed right-to-left and left-to-right text order.
5. Test CJK extraction and output with representative fonts.
6. Test Arabic and Indic text without claiming shaping support.
7. Test npm embedded-font missing-file errors.
8. Test npm fonts missing required glyphs.
9. Evaluate optional Python font embedding against consumer demand.
10. Evaluate optional Android font embedding against consumer demand.
11. Document font licensing, shaping, and substitution limits.
12. Propose compatible font changes only after the evaluations.

### Objective M evidence and decisions

- **M01-M04, M06:** The [fidelity matrix](../README.md#international-text-and-pdf-fonts)
  separates logical text from what a viewer displays. The
  [shared Unicode fixture](../test-fixtures/unicode-sequences.json) exercises
  UTF-8 input to Markdown and HTML and extraction from generated DOCX in all
  three platform suites. It distinguishes precomposed from decomposed marks,
  includes a ZWJ emoji and both text and emoji variation selectors, and checks
  logical order across mixed Hebrew, Arabic, digits, and Latin. The Arabic and
  Devanagari sample checks code-point retention, not PDF shaping.
- **M05, M08:** The same fixture covers Han, kana, and Hangul outside PDF.
  An npm PDF using Noto Sans CJK SC Regular returned the full CJK sample from
  both npm and Python PDF extraction. The npm regression test with Liberation
  Sans shows that embedding alone does not preserve unsupported ideographs:
  the two characters are lost, while surrounding Latin text remains extractable.
  Python's existing built-in font regression covers CJK replacement.
- **M07, M11:** npm tests assert `ENOENT` and the path for nonexistent
  regular and explicitly selected bold fonts. The
  [npm font documentation](../npm%20package/README.md#presets-and-colors)
  distinguishes this error from missing glyphs and explains licensing,
  shaping, and substitution limits.
- **M09 (Python):** A direct ReportLab `TTFont` probe using Liberation Sans
  preserved supported Cyrillic on extraction. The application still selects
  built-in faces. An opt-in API would need explicit regular/bold handling and
  safe management of ReportLab's process-wide font registration; a font family
  name should not start loading files or change the default output.
- **M10 (Android):** The PDFBox backend currently measures, wraps, and
  substitutes glyphs using built-in `PDType1Font` faces. A possible opt-in
  implementation would load `PDType0Font` from a caller-owned source for the
  active document and use that face consistently for measurement and output.
  Glyph coverage, subset size, resource cleanup, and behavior on supported API
  levels would need representative Android tests before shipping. This is a
  feasibility assessment, not an implemented or validated embedding API.
- **M12:** Defer both new APIs. The earlier completed font tickets
  [#115](https://github.com/niktifin47/document-format-toolkit/issues/115)
  and [#118](https://github.com/niktifin47/document-format-toolkit/issues/118)
  establish prior npm work, not Python or Android demand. A review of public
  repository font issue titles and the M09/M10 discussions found no separate
  consumer reports or reactions for those two platforms at evaluation time.
  This does not rule out demand outside the repository. Revisit when a consumer
  can provide a reproducible script/font use case; start with an opt-in
  regular/bold API on the requested platform, preserve defaults, and test
  missing files, missing glyphs, extraction, and layout separately. Do not
  bundle fonts or promise shaping as part of embedding.

To reproduce the positive CJK case, use
[Noto Sans CJK SC Regular from the Sans 2.004 release](https://github.com/notofonts/noto-cjk/blob/Sans2.004/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Regular.otf)
(SIL Open Font License; SHA-256
`2c76254f6fc379fddfce0a7e84fb5385bb135d3e399294f6eeb6680d0365b74b`).
The font is not downloaded by CI or added to the toolkit. From the npm package
directory after `npm ci`, run this as an ES module with `NOTO_CJK_FONT` set to
the local font path:

```js
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { formatContent } from "./src/index.ts";

const regular = process.env.NOTO_CJK_FONT;
assert.ok(regular, "Set NOTO_CJK_FONT to the downloaded OTF file");
const { CJK } = JSON.parse(await readFile("../test-fixtures/unicode-sequences.json", "utf8"));
const pdf = await formatContent(CJK, ".txt", ".pdf", { pdfFonts: { regular } });
assert.equal(await formatContent(pdf, ".pdf", ".md"), `${CJK}\n`);
```

This checks text extraction, not the glyph appearance or locale-specific CJK
forms in a viewer.

## Objective N: Accessible output and presentation (P2)

HTML, DOCX, and PDF use styles, and custom color contrast is not
automatically checked. Existing formatting remains the baseline.

See the [accessibility evaluation](ACCESSIBILITY.md) for reproduction steps,
measured findings, and follow-up priorities.

1. Define an accessibility evaluation checklist for generated output.
2. Check HTML heading order for representative input.
3. Check list semantics in generated HTML.
4. Check document language handling and document current behavior.
5. Measure built-in palette contrast after sRGB conversion.
6. Measure custom-palette contrast after harmonization.
7. Check readable text when backgrounds are printed or disabled.
8. Check DOCX headings and lists in common viewers.
9. Evaluate PDF reading order and text extraction.
10. Evaluate whether tagged PDF is feasible without breaking output.
11. Document current accessibility limitations and caller responsibilities.
12. Prioritize fixes using actual findings and representative tests.

## Objective O: Reliable CLI automation (P2)

Both CLIs already support JSON errors, pipes, overrides, and batches.
Batch conversion currently stops after failure without rolling back earlier
outputs.

1. Specify current batch partial-success behavior with examples.
2. Test preflight name collisions and existing destinations.
3. Test a failure after one successful batch output.
4. Test unwritable output directories.
5. Test binary stdin/stdout with empty and truncated input.
6. Test interrupted pipes and nonzero exit codes.
7. Test JSON error records for supported handled failures.
8. Verify warning output does not corrupt binary stdout.
9. Test explicit format overrides against misleading extensions.
10. Check paths with spaces and non-ASCII characters on supported systems.
11. Evaluate opt-in rollback only if partial output causes real problems.
12. Update the CLI guide with verified automation recipes.

## Objective P: Public API compatibility and errors (P1)

The three libraries expose capability, error, and resource-limit contracts.
Keeping those contracts stable matters to downstream developers.

1. Inventory public exports and supported signatures.
2. Record current exception inheritance and error categories.
3. Test unsupported extensions and missing optional dependencies.
4. Test invalid options without changing existing defaults.
5. Test positive-integer resource-limit boundaries.
6. Verify byte versus Unicode-code-point accounting.
7. Test malformed UTF-8 and error context.
8. Verify format capability results match actual supported operations.
9. Test lazy optional imports without installed PDF dependencies.
10. Exercise Python and TypeScript APIs from built packages.
11. Document compatibility and deprecation criteria for future changes.
12. Add a consumer regression case for any confirmed API defect.

## Objective Q: Performance and resource observability (P2)

The existing roadmap calls for benchmarks; synthetic PDF numbers are not
general performance guarantees. Hostile PDF measurements depend on objective I.

1. Define representative non-sensitive benchmark inputs. **Q01 evidence:** use
   the [cross-format benchmark input policy](SECURITY.md#cross-format-benchmark-input-policy),
   which separates synthetic baselines and bounded scale-ups for every supported
   format family and requires provenance, reproducibility, and privacy checks.
2. Measure small and large plain-text conversion.
3. Measure DOCX extraction and rendering separately.
4. Measure ODT and RTF extraction where supported.
5. Measure HTML and Markdown parsing separately.
6. Measure output generation by format.
7. Record peak process memory, not just language heap.
8. Measure repeated conversions for resource retention.
9. Compare platform results without assuming identical hardware.
10. Document stdio buffering and batch memory behavior.
11. Agree on meaningful regression budgets before enforcing them.
12. Add only stable, bounded performance checks to automation.

## Objective R: Test and CI reliability (P1)

Platform coverage gates and fuzz tests already exist. Android emulator tests
are documented but were intentionally deferred from CI.

1. Inventory current shared fixtures and platform-specific gaps.
2. Make new fixtures deterministic and redistributable.
3. Test CI change detection for shared fixture changes.
4. Verify required-check behavior for skipped platforms.
5. Check coverage reports for subprocess execution.
6. Exercise installed Python wheel in a clean environment.
7. Exercise packed npm exports on supported Node versions.
8. Exercise Android integration in a consumer project.
9. Collect repeated emulator boot and test timings.
10. Measure emulator flakiness before proposing CI execution.
11. Retain actionable failure artifacts without sensitive documents.
12. Document local reproduction steps for verified CI failures.

## Objective S: Release and distribution confidence (P1)

Release provenance and SBOMs already exist. npm publication and WinGet
submission remain maintainer-controlled, and source-archive reproducibility
has not been established.

1. Verify the release checklist against current artifacts.
2. Test wheel and source-archive installation independently.
3. Verify release checksums against downloaded artifacts.
4. Verify wheel and Windows ZIP attestations.
5. Check SBOM contents and known inventory limitations.
6. Repeat independent wheel builds with pinned inputs.
7. Investigate source-archive timestamp differences.
8. Document whether reproducible builds are actually achieved.
9. Dry-run npm package contents and supported imports.
10. Verify npm provenance prerequisites without publishing.
11. Validate generated WinGet manifests without submitting them.
12. Review Android distribution demand before revisiting the documented source-inclusion decision.

## Objective T: Project governance and documentation accuracy (P1)

The project contains completed work, outstanding representative-device PDF
evidence, and older milestones whose state may not reflect their issue status.
Changes to existing GitHub resources require approval.

1. Inventory open objectives, issues, and repository milestones.
2. Check closed issues against merged code, not PR descriptions alone.
3. Identify milestones with no open issues for human review.
4. Verify the current states of #92 and the D milestone issues.
5. Reconcile roadmap statements with merged E-H work.
6. Separate released behavior from unreleased `main` behavior.
7. Check examples against built package APIs.
8. Check format and fidelity documentation against fixtures.
9. Check error and resource-limit documentation against contracts.
10. Define a consistent evidence standard for marking work complete.
11. Propose, but do not automatically apply, milestone status changes.
12. Review priorities quarterly or when significant consumer evidence changes.

### Objective T evidence index, 2026-12-29

At main revision `2dc4a1446e005cf881c92c92228043bf262e78cf`, GitHub
reported all twelve task issues closed as completed and the following
associated PRs merged into `main`. The dated reviews below retain their
individual scope, evidence, validation and limitations.

| Task | Issue | Merged evidence |
| --- | --- | --- |
| T01 | [#329](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/329) | [#430](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/430) |
| T02 | [#330](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/330) | [#447](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/447) |
| T03 | [#331](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/331) | [#440](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/440) |
| T04 | [#332](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/332) | [#439](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/439) |
| T05 | [#333](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/333) | [#445](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/445) |
| T06 | [#334](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/334) | [#446](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/446) |
| T07 | [#335](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/335) | [#443](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/443) |
| T08 | [#336](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/336) | [#442](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/442) |
| T09 | [#337](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/337) | [#431](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/431) |
| T10 | [#338](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/338) | [#448](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/448) |
| T11 | [#339](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/339) | [#450](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/450) |
| T12 | [#340](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/340) | [#452](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/452) |

These are bounded reviews, not proof that every historical issue was audited,
that proposed milestone changes were applied, or that representative-device
PDF evidence exists. Inventories and release status can change; T12's periodic
review remains ongoing.

### Governance review, 2026-12-23

The code review used commit `fb32a658269c0d3df00e4a23aa3dfd2c20b70290`;
GitHub counts below are a snapshot at approximately 16:58 UTC and will change.
The issue inventory excludes pull requests and the milestone inventory includes
both open and closed milestones. Reproduce the underlying paginated lists with:

```sh
gh api --paginate 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues?state=open&per_page=100'
gh api --paginate 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/milestones?state=all&per_page=100'
```

**T01, T03, T04, T11 — inventory and decisions.** There were 87 open issues:
10 objective trackers (#185, #198, #224, #237, #289, #328, #350, #351,
#353, #354), and 77 milestone-assigned tasks: I 1, J 12, L 12, M 12, Q 12,
T 12, U 8, V 2, X 5, Y 1. There were 287 repository milestones, 188 open;
111 open milestones had no open issues. Their milestone numbers are 1-24,
35-79, 95-114, 116-121, 236-240, 254-255, 264, and 279-286. Review these
as candidates, not automatic closures: zero open issues does not establish
that a closed issue was completed or its acceptance criteria were met.
In particular, #92 and #82 are closed as completed, and no D01-D15 milestone
has an open issue; the earlier statement that #92 remained open was stale.
The [PDF evidence](SECURITY.md#pdf-isolation-example) preserves the distinction
between synthetic or emulator measurements and unmeasured physical devices.
Propose closing D10 milestone 44 after owner review of #92 and the linked
benchmark evidence; the other 110 candidates require individual review.
Do not change unrelated milestone states without separate approval.

**T04 recheck, 2026-12-29.** At `61b731cdf8567196e4d7a5298e90ff5740776833`,
GitHub still reported #92 closed as completed, not open. D01-D15 are
milestones 35-49; each remained open with zero open issues and one closed issue.
The D10 milestone's sole issue is #92. Recheck the live state with the
paginated milestone command above, `gh issue view 92 --json state,stateReason,milestone`,
and `gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues?state=all&milestone=44&per_page=100'`.
Milestone counters include pull requests, so inspect their membership before
interpreting changes. This is a status check, not a new verification of every
closed issue's acceptance criteria or authorization to close milestones.

**T03 inventory refresh, 2026-12-29.** At approximately 15:44 UTC, the
repository had 287 milestones, of which 161 were open. The 140 open milestones
with zero open items were numbered 1-24, 35-79, 95-133, 146-157, 217,
236-240, 242, 254-255, 264-266, and 279-286. These are candidates for human
review, not a recommendation to close them. The snapshot can change as issues,
pull requests, or milestones change.

To reproduce the candidate list, including titles and links, request every page:

```sh
gh api --paginate 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/milestones?state=open&per_page=100' \
  --jq '.[] | select(.open_issues == 0) | {number, title, open_issues, closed_issues, html_url}'
```

An open milestone with no open items is included, whether it has closed items
or none; a closed milestone or one with an open item is not. GitHub's counters
include pull requests as well as issues.
For each candidate, inspect its linked issues and pull requests, closure
reasons, merged changes, and acceptance evidence before proposing a disposition.
Zero open items does not prove completion, particularly when an item was closed
as not planned. If the API request fails or access is incomplete, do not treat
partial output as a complete inventory. No milestone state was changed.

**T11 status proposals, 2026-12-29.** At approximately 16:09 UTC, a
paginated REST inventory returned 287 milestones: 158 open and 129 closed.
Of the open milestones, 145 had no open items and at least one closed item;
13 had open items. These counts include pull requests and can change during
pagination. This review used `6b26751ff4663a25b264188e0b980911a6b4b0f4`
for repository evidence and did not verify every milestone.

- **Propose closing [T03 milestone 244](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/milestone/244),
  subject to owner review.** Its sole item, #331, was closed as completed.
  The merged [T03 inventory](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/blob/6b26751ff4663a25b264188e0b980911a6b4b0f4/docs/OBJECTIVES_I_T.md#L365-L387)
  records the candidate list, reproduction command, counter and failure
  boundaries, and a decision to defer individual closures. No implementation
  changed, so implementation-specific tests did not apply. PR #440 reports
  Ruff, pytest, and build passing, with one Windows ACL test skipped; this
  review did not rerun those historical checks.
- **Keep [T11 milestone 252](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/milestone/252)
  open for now:** its sole item #339 was still open at this snapshot. Review
  the merged evidence and current membership before any later decision.
- **Defer [milestone 1](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/milestone/1)
  and [D10 milestone 44](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/milestone/44):**
  neither had open items, but this review did not map every acceptance
  criterion to validated evidence. The earlier D10 proposal is not an
  authorization or a substitute for that review; #92's completed state does
  not establish physical-device PDF bounds.

Reproduce the snapshot counts with the paginated all-state milestone command
in the governance review above. Use the filtered T03 command for the candidate
list, and inspect each candidate's complete membership, including pull requests:

```sh
gh api --paginate 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues?state=all&milestone=244&per_page=100'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/milestones/244'
```

Replace `244` with the milestone being reviewed. Check closure reasons and
the completion evidence standard below; a `not_planned` or unknown closure,
an open item, incomplete API output, or missing acceptance evidence prevents
an automatic completion recommendation. Empty milestones likewise require a
scope decision, even though none were observed in this snapshot. These are
proposals only: no milestone state was changed.

**T02 and T05 — merged-code sampling.** The closed E-H trackers are #98,
#114, #130 and #146. This is a representative check, not an independent audit
of every closed issue: E01/E02 (#99/#100) are reflected in
[`errors.py`](../Linux_MacOs_Windows%20support/src/api_format_fix/errors.py)
and unsupported-format tests; F07/F08 (#121/#122) in
[`test_docx_tables.py`](../Linux_MacOs_Windows%20support/tests/test_docx_tables.py)
and [`test_docx_content_omissions.py`](../Linux_MacOs_Windows%20support/tests/test_docx_content_omissions.py);
G CLI behavior in [`test_cli.py`](../Linux_MacOs_Windows%20support/tests/test_cli.py);
and H01/H04 (#147/#150) in the workflow pinning and permission tests in
[`test_coverage_gate.py`](../Linux_MacOs_Windows%20support/tests/test_coverage_gate.py).
These support the roadmap statements without claiming that every feature or
historical issue was reverified.

**T02 closed-issue recheck, 2026-12-29.** Against main revision
`8dce1d807909da56b124b78f1dfb35bc21b0cc59`, GitHub reported each issue
below closed as completed. The review compared issue scope with current source,
tests, and documentation rather than relying on PR descriptions:

| Closed issues | Merged-code evidence | Boundary of the check |
| --- | --- | --- |
| [#99](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/99), [#100](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/100) | [`errors.py`](../Linux_MacOs_Windows%20support/src/api_format_fix/errors.py) defines the common base and a `ValueError`-compatible unsupported-format error; [`renderer.py`](../Linux_MacOs_Windows%20support/src/api_format_fix/renderer.py) raises it for unsupported formats. | The selected tests check built-in compatibility and unsupported or missing input/output extensions; they do not prove every error path or cross-platform parity. |
| [#121](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/121), [#122](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/122) | The Python DOCX reader iterates table rows and cells; the [fidelity matrix](../README.md#conversion-fidelity-matrix) documents extracted cell text and omitted images. | The selected tests exercise a two-by-two table and image alt-text omission, not full table layout or all nested structures. |
| [#147](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/147), [#150](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/150) | The [release build workflow](../.github/workflows/release.yml) has read-only contents permission; the [workflow tests](../Linux_MacOs_Windows%20support/tests/test_coverage_gate.py) check external action pins and release-job permission assignments. | These static checks do not prove action provenance or successful registry publication. |

From `Linux_MacOs_Windows support`, the following six tests passed on Windows
at that revision:

```powershell
python -m pytest -q tests\test_renderer.py::test_public_errors_have_shared_base_and_preserve_builtin_compatibility tests\test_renderer.py::test_unsupported_formats_fail_explicitly_for_in_memory_and_files tests\test_docx_tables.py tests\test_docx_content_omissions.py tests\test_coverage_gate.py::test_external_uses_are_pinned_and_checkout_is_consistent tests\test_coverage_gate.py::test_release_artifact_permissions_are_scoped_to_publishing_jobs
```

Decision: retain the sampled closure statuses; no discrepancy in these
specific claims warrants a follow-up change. This is not an audit of every
closed issue, every acceptance criterion, historical validation, or deployed
release. Do not infer completion of other issues from this sample.

**T06 — release boundary.** GitHub's latest release at review time was
[`v0.3.0`](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/releases/tag/v0.3.0),
published 2026-12-09; this checkout contains later work. For example, Android
now wraps malformed UTF-8 in `DocumentParseException` and rejects XML-invalid
DOCX text, while npm's PDF reader supplies standard-font data. Those changes
must not be attributed to the v0.3.0 tag. A GitHub release alone does not
verify that every registry or Android distribution contains those changes.

#### T06 release-boundary review, 2026-12-29

The latest GitHub release was `v0.3.0`, published 2026-12-09; its tag resolves
to `7be9edd79ddd78ef2cbe81f2222ce8c846a75bf3`. This review compares that tag
with main revision `8dce1d807909da56b124b78f1dfb35bc21b0cc59`, not with
subsequent commits:

| Area | `v0.3.0` tag | Reviewed `main` revision |
| --- | --- | --- |
| Python version | `api_format_fix.__version__` is `0.3.0`. | Still `0.3.0`; a version string alone does not identify this source revision. |
| npm identity | The source package is `@niktifin47/api-format-fix` version `0.3.0`. | The source package is `@niktifin42/api-format-fix` version `0.3.0`; its PDF reader also supplies PDF.js standard-font data using normalized paths. |
| Android file API | The tagged `ApiFormatFix` has no `formatFile` method. | `formatFile` reads the input before atomically replacing the destination; failures can still leave cleanup or filesystem errors for the caller to handle. |
| Android malformed UTF-8 | The decoder rejects malformed bytes, but does not wrap its decoding exception as `DocumentParseException`. | The decoder reports `DocumentParseException` with format and byte-offset context and retains the cause. |

The npm [PDF tests](../npm%20package/test/formats.test.ts) exercise normalized
Windows and POSIX font paths and standard-font extraction. Android's
[`AtomicFileConversionTest.kt`](../mobile%20development%20support/android/src/test/kotlin/com/niktifin47/apiformatfix/AtomicFileConversionTest.kt)
covers successful replacement and malformed or oversized inputs preserving an
existing destination; [`ApiFormatFixTest.kt`](../mobile%20development%20support/android/src/test/kotlin/com/niktifin47/apiformatfix/ApiFormatFixTest.kt)
covers malformed UTF-8 across byte entry points. These are source/test
comparisons, not tests of installed registry artifacts or physical devices.

On 2026-12-29, PyPI metadata listed LFSDC `0.3.0` as latest and npm metadata
listed `@niktifin42/api-format-fix` `0.3.0` as latest. The public npm lookup for
the tag's `@niktifin47/api-format-fix` name returned 404. Metadata and matching
version numbers do not establish that either registry artifact matches the tag
or this main revision. Android source inclusion depends on the revision used;
a configured publishing workflow does not establish Maven availability.
For installed packages, inspect the actual artifact and its release evidence
before assuming the later behavior.

From a checkout with the tag and reviewed commit available, reproduce the
source comparison with:

```sh
git rev-parse 'v0.3.0^{}'
git show 'v0.3.0:Linux_MacOs_Windows support/src/api_format_fix/__init__.py'
git show '8dce1d807909da56b124b78f1dfb35bc21b0cc59:Linux_MacOs_Windows support/src/api_format_fix/__init__.py'
git diff v0.3.0 8dce1d807909da56b124b78f1dfb35bc21b0cc59 -- 'npm package/package.json' 'npm package/src/readers/pdf.ts' 'mobile development support/android/src/main/kotlin/com/niktifin47/apiformatfix/ApiFormatFix.kt'
python -m pip index versions LFSDC
npm view @niktifin42/api-format-fix version
npm view @niktifin47/api-format-fix version
```

The registry lookups are live and can change or fail. This review makes no
claim that every behavior was compared or that any release was published
after the snapshot; no compatibility change is proposed.

**T07 — examples.** The Python example ran against a freshly built wheel in
an isolated environment. The npm example type-checked and ran against the
built package; its packed consumer test also passed. The Android example runs
as both a JVM unit test and a release-AAR consumer test. These checks do not
establish device behavior or confirm published registry packages.
On Windows, Python lint and build passed and the suite passed 394 tests with
one Windows ACL skip; npm typecheck and build passed and the suite passed 125
tests with the same platform-specific skip. Android unit, assembly, lint, and
AAR-consumer checks passed with JDK 17 and the Android SDK.

**T08 and T09 — fidelity and contracts.** The
[shared vectors](../test-fixtures/cross-platform-contract.json) cover sampled
UTF-8, DOCX whitespace, malformed inputs, hidden characters, capabilities,
and limit units; platform tests also cover DOCX table/image omissions and
HTML escaping. The [fidelity matrix](../README.md#conversion-fidelity-matrix)
describes extraction rather than layout preservation. The
[error and limit reference](API_REFERENCE.md#errors-and-limits) matches the
typed-error and boundary tests, including per-part versus archive-total limits.
This is sampled evidence, not proof for every input/output pair or an assurance
that parser startup is bounded.

**T08 fixture review, 2026-12-29.** Against main revision
`a6ca0cea9c11844d1bbde3ecfb5706f168b0ad80`, the
[extraction fixtures](../test-fixtures/extraction-fidelity.json) and their
[Python](../Linux_MacOs_Windows%20support/tests/test_renderer.py),
[npm](../npm%20package/test/formats.test.ts), and
[Android](../mobile%20development%20support/android/src/test/kotlin/com/niktifin47/apiformatfix/CrossPlatformContractTest.kt)
tests support the README's sampled DOCX and PDF extraction boundaries; Python
and npm also exercise its ODT whitespace and RTF Unicode examples. The shared
contract samples malformed UTF-8 and DOCX and the Android input exclusions;
npm separately checks malformed ODT. Existing Python and npm ODT tests also
show that headings are recognized, so the README's conflicting text-only
description of ODT was corrected without changing conversion behavior.

On Windows, the following focused commands passed after installing npm
dependencies with `npm ci` and configuring the Android SDK. Run each from
the indicated platform directory:

```powershell
# Linux_MacOs_Windows support
python -m pytest -q tests\test_renderer.py -k 'extraction_fidelity or shared_malformed_inputs or extended_text_formats or rtf_and_odt_inputs or shared_capabilities'
# npm package
node --test --test-name-pattern='shared extraction fidelity fixtures|ODT input extracts headings|shared capabilities|malformed ODT' test\formats.test.ts
# mobile development support
.\gradlew.bat :android:testDebugUnitTest --tests 'com.niktifin47.apiformatfix.CrossPlatformContractTest'
```

The runs passed 9 Python cases, 7 npm tests including subtests, and 9 Android
Robolectric tests. These fixtures do not cover every format pair, arbitrary
documents, visual output, or physical-device behavior. The documented
Python nested-table and tracked-insertion differences and PDF reading-order
limitations remain; any compatibility-changing alignment requires separate
evaluation rather than a silent change.

**T10 and T12 — ongoing practice.** A completion decision must identify the
issue and exact revision, acceptance criteria, code or documentation evidence,
normal and boundary/failure checks where applicable, actual validation results
and skips, unresolved limitations, and an owner-approved disposition. A closed
issue or merged PR alone is insufficient. Revisit priorities at least quarterly
or sooner when substantial consumer evidence changes; record the date, evidence,
trade-offs and next review. This is a manual review cadence, not an automated
schedule or a promise to alter priorities. The current review recommends
retaining P1 for Objective I: #191 still lacks representative physical-device
evidence. Retain the existing P2 priorities for L and M pending new consumer
evidence; documented fidelity and glyph limitations remain, but this review
did not establish a new consumer-impact basis for reprioritizing them. No
priority change is recommended solely from issue or milestone counts.

### T12 priority review, 2026-12-29

This review used main revision `fee11a9a1896375abb430b056b959696f7c38017` and
GitHub issue and release metadata at approximately 16:11 UTC. The snapshot can
change. The following commands reproduce the metadata lookup; inspect issue
bodies and linked evidence as well, because state alone does not prove that
the acceptance criteria were met:

```sh
gh api --paginate 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues?state=open&per_page=100'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/185'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/191'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/224'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/237'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/375'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/376'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/388'
gh api 'repos/niktifin47/libaryformatAndStyleAndDocumentConversation/releases/latest'
```

- **Device confidence:** #191 was closed as not planned, not completed, and
  #185 is closed. The [PDF measurements](SECURITY.md#pdf-isolation-example)
  do not establish physical-device safety. Retain the P1 recommendation for
  open #375 and #376; #376 depends on #375, and #375 requires agreed device
  images and a runtime budget. Emulator evidence is not physical-device proof.
- **Fidelity and fonts:** retain P2 for L and M. Their trackers #224 and #237
  are closed, but the documented [extraction](../README.md) and
  [font limitations](#objective-m-international-text-and-pdf-fonts-p2) remain.
  The reviewed evidence did not establish a new consumer-impact basis for
  reprioritizing them; it is not an exhaustive survey of consumer demand.
- **Release:** #388 remains open and requires separate approval of the exact
  commit, versions and registries before publication. GitHub's latest release
  was v0.3.0; this is not evidence that a coordinated Maven and PyPI release
  or clean-consumer verification occurred.

Decision: recommend no priority changes from this bounded review and do not
change issue, project, milestone or release state as a result. Review again by
2027-03-29, or sooner if substantial consumer evidence changes. No automated
review is scheduled; the owner must arrange it. This review checks public
repository metadata and existing documentation, not private feedback or every
historical discussion, and does not add device or release measurements.

### Completion evidence standard

Use this standard for an issue, objective, or milestone completion decision.
Keep the evidence with the issue or in linked repository documentation; record
the review date and reviewer. Review the current acceptance criteria rather
than treating an earlier inventory as current.

1. Identify the item, its scope and dependencies, and the exact reviewed
   revision. Map each acceptance criterion to a permalink to the relevant
   merged code, documentation, test, or investigation and its result. For an
   objective or milestone, identify its constituent work and assess each
   applicable criterion; do not infer completion from a percentage.
2. Record reproducible commands, environment and actual outcomes, including
   normal, boundary and failure cases where applicable. Name skipped or
   unavailable checks and why; mark inapplicable cases as such with a reason.
   Link existing coverage instead of duplicating it. For investigations, record
   the observations, limitations and resulting decision even when no code
   change is justified.
3. Distinguish evidence on `main` from an unmerged PR and from a published
   release. Check the actual merged diff and relevant files, not just the PR
   description or a merge note. Record remaining limitations and whether they
   are outside the accepted scope or block a criterion.
4. Record the disposition and its rationale. Recommend completion only when
   every applicable criterion is supported and required validation is complete;
   otherwise record the missing evidence, blocker or proposed follow-up.
   Obtain the necessary owner approval before changing GitHub state.

For example, inspect the issue and any claimed PR with the following commands,
then inspect the linked diff, files and checks at the reported revision. Replace
the numbers with the item under review:

```sh
gh issue view 338 --repo niktifin47/libaryformatAndStyleAndDocumentConversation --json state,stateReason,milestone,body
gh pr view 443 --repo niktifin47/libaryformatAndStyleAndDocumentConversation --json state,mergedAt,mergeCommit,statusCheckRollup
```

These commands report GitHub metadata, not satisfaction of the issue's
criteria; PR #443 is an independent example, not evidence for #338. A
`not_planned` or unknown closure reason, a merged PR without criterion-level
evidence, a skipped required check, or incomplete API results is not proof of
completion. Zero open milestone items is only a review candidate: counters
also include PRs and automated merge-record issues. A reviewed item can be
complete with explicitly scoped limitations, but missing required evidence
must remain unresolved rather than being presented as a pass. This standard
does not automatically close issues or milestones or establish release status.

### T01 inventory refresh, 2026-12-25

The live inventory at approximately 09:27 UTC contained 33 open issues:
5 objective trackers (Q, T, U, X, and Y) and 28 milestone-assigned tasks
(Q11-Q12, T01-T12, U03-U10, X03-X04 and X08-X10, and Y10). It also contained
287 repository milestones: 166 open and 138 open milestones with no open issues.
These counts are a snapshot, not an approval to close milestones or change
project priorities.

Reproduce the issue and milestone counts with the paginated API queries below:

```sh
gh api --paginate --slurp 'repos/niktifin47/document-format-toolkit/issues?state=open&per_page=100'
gh api --paginate --slurp 'repos/niktifin47/document-format-toolkit/milestones?state=all&per_page=100'
```
