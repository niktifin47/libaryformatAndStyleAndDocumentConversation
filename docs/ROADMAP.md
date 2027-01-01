# Development roadmap (10 stages)

For the approved follow-up planning objectives and milestones, see
[Objectives I-T](OBJECTIVES_I_T.md).

This roadmap describes the current checkout, not necessarily a published
package. The latest GitHub release at the 2026-12-23 review was
[v0.3.0](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/releases/tag/v0.3.0);
later Android and npm PDF changes are described in the
[release-boundary review](OBJECTIVES_I_T.md#t06-release-boundary-review-2026-12-29).

Objectives E-H cover typed errors, output fidelity, CLI improvements, and
release automation. Their closed trackers and representative merged-code
evidence are recorded in that review; remaining format and parser limitations
below still apply.

### E-H reconciliation, 2026-12-29

The following samples were checked against main revision
`97fb9618b8d37da133a86039441677210b008b47`; they connect the roadmap to
merged work rather than re-auditing every objective issue.

| Objective | Roadmap connection | Sampled evidence and boundary |
| --- | --- | --- |
| E: API and errors | Stage 5 | [#179](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/179) added typed errors. [Tests](../Linux_MacOs_Windows%20support/tests/test_renderer.py) cover unsupported and missing extensions; documented Android input gaps remain. |
| F: output fidelity | Stage 3 | [#180](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/180) added fidelity work. [Table](../Linux_MacOs_Windows%20support/tests/test_docx_tables.py) and [omission](../Linux_MacOs_Windows%20support/tests/test_docx_content_omissions.py) tests cover row-order extraction and omitted image alt text, not full layout preservation. |
| G: CLI | Stages 6-7, 10 | [#181](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/181) added CLI and developer documentation. [CLI tests](../Linux_MacOs_Windows%20support/tests/test_cli.py) cover JSON errors, binary standard streams and input-limit failures. |
| H: release safety | Stage 9 | [#164](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/164) hardened release automation. [Workflow tests](../Linux_MacOs_Windows%20support/tests/test_coverage_gate.py) check action pins and release-job permissions; they do not prove a registry deployment succeeded. |

From `Linux_MacOs_Windows support`, the following sampled checks passed on
Windows (7 tests). They can be repeated at the revision above:

```powershell
python -m pytest -q tests\test_renderer.py::test_unsupported_formats_fail_explicitly_for_in_memory_and_files tests\test_docx_tables.py tests\test_docx_content_omissions.py tests\test_cli.py::test_json_errors_preserve_usage_conversion_and_debug_status tests\test_cli.py::test_stdio_carries_only_document_bytes_and_enforces_input_limit tests\test_coverage_gate.py::test_external_uses_are_pinned_and_checkout_is_consistent tests\test_coverage_gate.py::test_release_artifact_permissions_are_scoped_to_publishing_jobs
```

Decision: retain the completed roadmap items and the unchecked limitations
below. Tracker closure and these samples do not establish complete parity,
visual fidelity, release availability, or exhaustive coverage.

## Stage 1 - Stabilize and release current fixes
- [x] Shipped [v0.2.0](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/releases/tag/v0.2.0) with a Python wheel, source archive, Windows CLI ZIP, and checksums.
- [x] Added CLI version and diagnostics commands, Android capability discovery, RTF regression coverage, and [release guidance](../CONTRIBUTING.md).

## Stage 2 - Harden RTF/legacy decoding
- [x] Encoding fallback for unknown/malformed ANSI code pages, tolerant decoding, and normalized parser failures.
- [ ] Expand control-word/Unicode edge-case corpus and fuzz/property-style tests.

## Stage 3 - Improve DOCX/PDF fidelity
- [x] Preserve DOCX list types and numbering restarts; document the remaining fidelity limits.
- [ ] Preserve more extractable structure/metadata where feasible, add golden tests, and document fidelity limits.

## Stage 4 - Resource-limit and threat-model hardening
- [x] Documented limits/sandbox boundaries in README; resource-limit tests cover key paths.
- [x] Limit DOCX/ODT archive expansion, ZIP entry counts, and central-directory size.
- [ ] Tighten/enforce limits across all parsers (incl. ODT/PDF internals) and add hostile-input diagnostics.

## Stage 5 - Android/Python parity
- [x] Android exposes capability discovery API; format gaps documented.
- [x] Document cross-platform error categories and explicitly gate unsupported Android inputs.
- [ ] Revisit missing Android inputs when consumer evidence warrants it.

## Stage 6 - CLI UX
- [x] `--version`, `--diagnostics`, `--list-presets`, `--debug`, hidden-char prompt/flag.
- [x] Python and npm share exit-code conventions and support [JSON errors, stdin/stdout, format overrides, and batch conversion](CLI.md).

## Stage 7 - Configurable templates
- [x] Both CLIs support [validated style configuration and theme previews](CLI.md).

## Stage 8 - Quality and observability
- [ ] Coverage expansion, edge-case corpus, benchmarks, structured diagnostics hooks.

## Stage 9 - Packaging and distribution
- [x] Documented release validation, Python publication, checksums, and Windows release packaging.
- [x] Documented [Android source inclusion](ANDROID_INTEGRATION.md) as a supported integration path; Maven publishing is configured but requires deployment and availability verification.
- [ ] Continue evaluating reproducibility and registry distribution; a generated WinGet manifest is not a published package.

## Stage 10 - Ecosystem and integrations
- [x] Add [runnable API examples](EXAMPLES.md), [generated API references](API_REFERENCE.md), and [error migration guidance](ERROR_MIGRATION.md).
- [ ] Evaluate wrapper and service integrations as consumer needs emerge.
