# Contributing

1. Use Python 3.10 or later. The Android module requires JDK 17 and Android SDK 35, and the TypeScript package requires Node.js 22.18 or later.
2. In an activated virtual environment, run `python -m pip install --upgrade pip`. Then, in `Linux_MacOs_Windows support`, install development dependencies with `python -m pip install -e ".[all,dev]"`.
3. Add focused tests for behavior changes and update the README for user-facing options.
4. In `Linux_MacOs_Windows support`, run `python -m ruff check .`, `python -m pytest`, and `python -m build`.
5. In `mobile development support`, run `.\gradlew.bat :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Windows or `bash ./gradlew :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Linux/macOS.
6. When changing the TypeScript package, run `npm ci`, `npm run typecheck`, `npm test`, `npm run build`, and `npm run test:packed` in `npm package`.
7. Open a pull request against `main`. CI runs the affected platforms' checks and reports skipped platforms in the stable `CI` summary. The always-run summary passes only when affected platform jobs succeed and unaffected platform jobs are skipped; unexpected statuses fail the summary. Changes to shared CI configuration run all checks. CodeQL runs all configured languages on pull requests and weekly, and affected languages on other changes. Full PR analysis lets code scanning compare all configurations with `main`.

## Test fixtures

- Put data shared by multiple platform suites in the repository-root `test-fixtures/`; keep platform-specific generators and samples with their test suite.
- Prefer small, synthetic inputs authored in the repository. Never add private user documents. For externally sourced samples, record the source and a license or terms that explicitly permit redistribution; public availability alone is not permission to commit a copy.
- Generate binary samples at test time when practical. Fix random seeds and time-dependent metadata, and add a focused repeatability check when byte-for-byte output matters. Record generator/runtime versions when they affect the output.
- Keep shared fixtures covered by the applicable platform tests. CI routes changes under the repository-root fixture directory to Python, Android, and npm checks; the platform-change regression test verifies this routing. For PDF benchmark sample generation, fixed seeds, hashes, and measurement provenance, follow the [PDF reproducibility contract](docs/SECURITY.md#reproducibility-contract).

The npm coverage-tool chain previously resolved vulnerable `glob@7.2.3`
through `c8` and `test-exclude` (GHSA-c6wh-w8c3-cv3g, affecting `glob` through
14.0.5). It is development-only; the production-only audit found no
vulnerabilities. Keep the [scoped coverage-tool overrides](npm%20package/package.json)
for `glob` and `minimatch` until upstream
dependency ranges include patched versions, and verify changes with `npm audit`
and `npm run coverage`. This dev-tooling update introduces no platform-specific
behavior.

Document input is untrusted. Keep output escaping and explicit optional-dependency errors intact.

Pin external GitHub Actions in workflows and composite actions to full 40-character commit SHAs from the upstream repository. When updating a pin, verify the release tag resolves to that commit (dereference annotated tags) and update the inline version comment. Keep repository-local `./` action paths unchanged. This pins direct references, not dependencies fetched by the actions themselves.

Keep the `actions/checkout` pin in sync across all workflows, including release
jobs. Checkout v5 uses Node.js 24 on the GitHub-hosted runners; self-hosted
runners would need Actions Runner v2.327.1 or newer.

[Dependabot](.github/dependabot.yml) checks every Monday at 03:00 UTC for updates
to GitHub Actions, Python (`pip`), npm, and Android (Gradle). It proposes a
release only after it has been public for seven days. Minor and patch updates
share one pull request per ecosystem, and major updates arrive separately. Each
pull request covers every listed directory, so a dependency is updated
everywhere it is used. Security updates ignore the schedule and the seven-day
wait and arrive as individual pull requests.
List each composite action's directory explicitly: the Actions root entry
discovers workflows but does not scan nested composite actions. List each
standalone Gradle build too, including the consumer samples, because they are
not subprojects of the library build. Review update PRs before merging,
including verifying new action pins and their release tags.

## Changelog and package versions

The latest non-`Unreleased` release heading in `CHANGELOG.md` is the canonical
release version. Package metadata mirrors it and is checked in CI, so update
all mirrors in the same version-bump change. For a coordinated version bump,
update the changelog heading, the Python
`api_format_fix.__version__`, `npm package/package.json`, and both the top-level
and root-package versions in `npm package/package-lock.json` together.
Add the new release heading above older releases as `## X.Y.Z` or
`## X.Y.Z - YYYY-MM-DD` (a shared prerelease suffix is also allowed). CI skips
an `Unreleased` heading so ordinary changes can add notes there without a bump.

The CI check runs on every pull request and push to `main`, even for
changelog-only changes, without installing either package. Run it locally
from the repository root:

```shell
python scripts/check_release_versions.py
```

The check compares source versions to the latest release heading; it does not
validate Git tags, require a version to be published, or change the release
workflow. npm publication remains separate from the GitHub/PyPI release.

Maven is versioned independently of the changelog, Python, and npm.
Coordinated releases take explicit Python and Maven versions; the Python
tag is `v<Python version>`.

### Coordinated release preflight

The [manual coordinator](.github/workflows/coordinated-release.yml) accepts
stable Python `X.Y.Z` and Maven `X.Y` or `X.Y.Z` versions from a clean checkout.
It requires the dispatch ref and full approved SHA to match, plus an existing
`v<Python version>` tag pointing to that exact SHA. It builds both platform
artifact sets, runs all CodeQL languages on that exact SHA, and verifies the
required check results before either registry publisher starts. A tag push
alone does not publish.

Before asserting that a version is unused, review PyPI's publication and deleted
file history and the Central Portal's staged, failed, and published deployments.
A public 404 cannot establish that a version or filename was never used. If
either history is unknown, stop rather than passing the confirmation flags.
For an initial release, provide both unused-version confirmations. For a
recovery in a new dispatch, select the prior workflow run ID and attempt along
with the relevant resume input. A GitHub rerun automatically selects the prior
attempt. The workflow restores the original distribution bytes, signed Maven
bundle, manifests, and deployment ledgers; it verifies their commit/version
identity and hashes before reconciling registry state. An uncertain PyPI upload
cannot be retried while the exact files remain unavailable unless the
maintainer explicitly confirms the version history.

```shell
python scripts/check_coordinated_release.py --approved-commit FULL_COMMIT_SHA --tag V_PYTHON_VERSION_TAG --python-version PYTHON_VERSION --maven-version MAVEN_VERSION --confirm-pypi-unused --confirm-maven-unused
```

The source mirror check `python scripts/check_release_versions.py` ensures
Python, npm, and changelog versions agree; Maven remains independently
versioned.

The preflight checks committed source metadata, the local tag and checkout, the
public PyPI and Maven registries, and the exact-SHA CI, CodeQL, Android, and
coverage results. Separate artifact validation verifies the generated Maven
metadata, files, local consumer, signatures, and checksums. Registry errors,
missing checks, and unknown outcomes block publication. The readiness variables
for protected environments and PyPI trust remain an owner-controlled
prerequisite; roadmap approval alone does not configure them or authorize a
live release.

## Android Maven Central releases

The Android release version is set independently in
`mobile development support/android/build.gradle.kts`. Update it before each
release; Maven Central versions cannot be overwritten. Confirm that the
`io.github.niktifin47` namespace is verified and the public GPG key is available
on a supported keyserver. Configure repository Actions secrets named
`MAVENCENTRALUSERNAME`, `MAVENCENTRALPASSWORD`, `MAVENSIGNINGKEY` (the complete
armored private key), and `MAVENSIGNINGPASSWORD`. Never commit these values.

After review and required CI pass on `main`, manually dispatch the
**Coordinated Maven and PyPI release** workflow. It requires the exact `main`
SHA, an existing `v<Python version>` tag pointing to that SHA, and separate
explicit Python and Maven versions. The Android artifact build, signature
checks, and local Maven consumer run without publishing credentials; a separate
protected job signs and uploads the verified artifact set, then records
Central's deployment ID, state, and hashes.

The workflow's `publish_approved` input defaults to `false`. A live publish
also requires the `maven-central` and `pypi` environments and the repository
variables `MAVEN_CENTRAL_ENVIRONMENT_READY=true` and
`PYPI_TRUSTED_PUBLISHER_READY=true`. Set those readiness variables only after
an owner verifies the environments' required reviewers and branch/tag policy,
the exact PyPI trusted-publisher identity, and credential authorization. The
publisher jobs fail closed until the external configuration is approved. No
settings or secrets are changed by the workflow code itself.

The pre-upload credential check rejects missing values without printing them.
It does not prove that tokens are authorized, unexpired, or associated with the
verified namespace. The signing step also requires the public key to be
available from the configured keyserver and verifies each detached signature
before the Central upload. Stop if any credential, namespace, or key state is
unknown.

For PyPI, verify the existing trusted publisher in PyPI's project settings
matches the GitHub owner and current canonical repository name, the workflow
filename `coordinated-release.yml`, and the `pypi` environment. A GitHub
workflow file or an earlier successful release does not prove that the current
PyPI-side trust configuration is correct. Do not change registry or
environment settings without separate owner approval.

### Credential rotation and signature verification

Rotate Central tokens and signing keys through approved owner-controlled
channels. Update the appropriate GitHub secrets without putting values in
command arguments, logs, commits, pull requests, or chat. Distribute the new
public key to a [Central-supported keyserver](https://central.sonatype.org/publish/requirements/gpg/)
and independently confirm its full fingerprint before retiring the old key or
token. Check expiration and revocation as well as namespace authorization.

In an isolated keyring, compare the imported public key's full fingerprint to
the independently trusted fingerprint, then verify every release artifact and
its detached signature:

```shell
gpg --fingerprint FULL_FINGERPRINT
gpg --verify ARTIFACT.asc ARTIFACT
```

A good signature alone does not establish the key owner's identity. Never
upload a release merely to test credentials or perform a rotation.

## Release workflow permissions

The reusable [release artifact builder](.github/workflows/release.yml) defaults
to `contents: read` and has no publishing permissions. The coordinating
[manual workflow](.github/workflows/coordinated-release.yml) also defaults to
read-only permissions and keeps publishing scopes on their individual jobs:

| Jobs | Configured permissions | Required for |
| --- | --- | --- |
| `python-distributions`, `windows-app`, and Android artifact preparation | `contents: read` | Checking out the exact approved SHA and transferring build artifacts. |
| `release-codeql` | `actions: read`, `contents: read`, `pull-requests: read`, `security-events: write` | Running Python, Java/Kotlin, and JavaScript/TypeScript analysis on the approved SHA. |
| `release-checks` | `contents: read`, `checks: read` | Requiring successful exact-SHA CI and CodeQL results. |
| `release-validation` | `contents: read`, `actions: read` | Validating both builds and restoring identity-bound artifacts during recovery. |
| `publish-maven` | `contents: read`, `checks: read`, `actions: read` | Rechecking required results after environment approval, verifying Central state, and restoring signed artifacts. |
| `publish-pypi` | `contents: read`, `checks: read`, `actions: read`, `id-token: write`, `attestations: write` | Rechecking required results after environment approval, PyPI Trusted Publishing in the `pypi` environment, and attesting the wheel and Windows ZIP. |
| `create-github-release` | `contents: write` | [Creating the GitHub Release and attaching verified assets](https://github.com/softprops/action-gh-release/blob/3bb12739c298aeb8a4eeaf626c5b8d85266b0e65/README.md#permissions). |

Each job-level permission block replaces the workflow default. Build and
consumer jobs receive no registry credentials. `actions: read` is limited to
the release validation and publishing jobs so they can restore artifacts and
state from a specifically selected earlier run; it grants no Actions write
permission. The GitHub Release job consumes a same-run artifact and does not
need an `actions` scope.

Attest the wheel and Windows ZIP in separate required steps after downloading
them and before PyPI publication. The release fails if either subject is
missing or attestation fails. No registry storage record permissions are
needed for these file attestations.

The [workflow at the v0.2.0 release commit](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/blob/e56cf4729689ca1737519cc25987e6632654768a/.github/workflows/release.yml)
used the same build and publish permissions before `attestations: write` was
added. In the [successful v0.2.0 run](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/47390982874),
both build jobs and both publishing steps succeeded.

## Python build reproducibility

The H07 evaluation compared SHA-256 for pairs of clean builds of the same
Python package sources on Windows 11 with Python 3.14.7 and `build==1.6.1`.
Each build used a separate source directory and isolated build environments.
Source file modification times differed between copies, but file contents and
build dependency versions were held constant. `python -m build` built the
wheel from the source distribution, as it does in the release workflow.

| Timestamp setting | Wheel | Source distribution (`.tar.gz`) |
| --- | --- | --- |
| `SOURCE_DATE_EPOCH` unset | Hashes differed; all 14 ZIP entry timestamps differed. | Hashes differed; all 35 tar member timestamps and the gzip header timestamp differed. |
| `SOURCE_DATE_EPOCH=1700000000` | Hashes matched; all 14 ZIP entry timestamps matched. | Hashes still differed; tar member and gzip header timestamps still differed. |

For both comparisons, the unpacked regular-file contents matched (14 wheel
entries and 29 source archive entries). To repeat the experiment, use a
disposable environment with the versions above and create a constraints file
outside the source copies:

```text
build==1.6.1
setuptools==84.2.1
wheel==0.48.0
packaging==26.4
```

The pinned inputs are committed in `release-build-constraints.txt`. The
reproducibility verifier creates two fresh source copies, assigns different
source modification times, waits between builds, sets
`SOURCE_DATE_EPOCH=1700000000`, and compares the wheel SHA-256 values:

```shell
cd "Linux_MacOs_Windows support"
python scripts/verify_reproducible_wheels.py
```

The S06 rerun used Python 3.14.7 and `build==1.6.1` with those pinned constraints.
The two wheels matched byte-for-byte. The S06 verifier is wheel-only and does
not compare source archives.

The S07 follow-up built source archives from two clean copies with source
modification times set 48 hours apart, using Linux, Python 3.12.3,
`build==1.6.1`, and the pinned build constraints. With
`SOURCE_DATE_EPOCH=1700000000`, the archive hashes differed, all 56 tar-member
timestamps differed, and the gzip header timestamps were `1797260388` and
`1797260390` (build-time values, not the fixed epoch). The source archive is
therefore not reproducible under this local toolchain, even with the fixed
epoch. This result is limited to the tested local environment.

The local wheel result does not establish reproducibility on the hosted
Ubuntu/Python 3.12 release runner or across toolchain versions. The release
build remains unchanged and does not promise byte-identical rebuilds. Before
making that claim, fix the release toolchain and source archive timestamps,
then compare both artifact hashes in independent builds on the release runner.

## Android revision-bound coverage baseline

Measure before changing production code or tests. Record `git rev-parse HEAD`
and `git status --short` together: a dirty checkout is not a baseline for its
HEAD commit. Use JDK 17 and set `ANDROID_HOME` to the installed SDK for this
shell only. Do not reuse another checkout's reports.

From the repository root, run this PowerShell block. It measures one clean
module build/test/report run and one forced warm test/report run. Dependency
downloads remain cached in both; "cold" does not mean a cleared machine cache.
Both use a fresh single-use Gradle daemon and disable the build cache. It
rejects missing/stale reports and failed/skipped tests before reporting counts.

```powershell
& {
    $ErrorActionPreference = "Stop"
    git rev-parse HEAD
    git status --short
    Get-Content (Join-Path $env:ANDROID_HOME "platforms\android-35\source.properties")
    Get-Content (Join-Path $env:ANDROID_HOME "build-tools\35.0.0\source.properties")
    Push-Location "mobile development support"
    try {
        .\gradlew.bat --version
        if ($LASTEXITCODE -ne 0) { throw "Cannot identify Gradle/JDK" }
        foreach ($mode in @("cold", "warm")) {
            $tasks = if ($mode -eq "cold") {
                @(":android:clean", ":android:testDebugUnitTest", ":android:createDebugUnitTestCoverageReport")
            } else {
                @(":android:testDebugUnitTest", "--rerun", ":android:createDebugUnitTestCoverageReport", "--rerun")
            }
            $start = Get-Date
            .\gradlew.bat @tasks --no-build-cache --no-daemon --console=plain
            $elapsed = ((Get-Date) - $start).TotalSeconds
            if ($LASTEXITCODE -ne 0) { throw "$mode run failed" }
            $report = Get-Item "android\build\reports\coverage\test\debug\report.xml"
            $tests = @(Get-ChildItem "android\build\test-results\testDebugUnitTest\TEST-*.xml")
            if ($report.LastWriteTime -lt $start -or $tests.Count -eq 0 -or
                ($tests | Where-Object LastWriteTime -lt $start)) {
                throw "Missing or stale $mode reports"
            }
            python ..\scripts\check_coverage.py android $report.FullName
            if ($LASTEXITCODE -ne 0) { throw "$mode coverage gate failed" }
            [xml]$coverage = Get-Content $report.FullName
            foreach ($source in $coverage.report.package.sourcefile) {
                $source.name
                $source.counter | Where-Object type -In "LINE", "BRANCH" | Format-Table
            }
            $totals = @{tests=0; failures=0; errors=0; skipped=0; time=0.0}
            foreach ($test in $tests) {
                [xml]$suite = Get-Content $test.FullName
                foreach ($key in @("tests", "failures", "errors", "skipped", "time")) {
                    $totals[$key] += [double]$suite.testsuite.GetAttribute($key)
                }
            }
            if ($totals.tests -eq 0 -or $totals.failures -or $totals.errors -or $totals.skipped) {
                throw "Incomplete or failing $mode test inventory"
            }
            "$mode wall seconds: $elapsed"
            $totals | ConvertTo-Json
        }
    } finally { Pop-Location }
}
```

### U01 baseline and U02 behavior priorities

Measured on 2026-12-11 at clean commit
`42cfc87080fbf58412b4573faee9de0582b88a27`, before the Android first-batch
changes: Windows 11 amd64, Oracle JDK 17.0.12+8, Gradle 9.9.3, AGP 9.5.3,
Android SDK 35 revision 2, Build Tools 35.0.0, Robolectric SDK 35,
JaCoCo 0.8.12. These are JVM/Robolectric results, not device results.

| Source | Covered/total lines | Covered/total branches |
| --- | --- | --- |
| `ApiFormatFix.kt` | 962/1077 | 611/814 |
| `OklchColor.kt` | 60/60 | 68/68 |
| Aggregate | 1022/1137 | 679/882 |

Both runs passed 47 tests with zero failures, errors, or skips and identical
coverage. Clean wall time was 23.214 seconds; warm wall time was 13.590 seconds.
Summed JUnit suite times were 3.896 and 3.914 seconds respectively. These are
single observations on a shared host, not performance budgets. The existing
coverage gate passed; its thresholds were not changed.

The following U02 ranking uses the baseline JaCoCo method/line counters and
caller-visible consequences. Locations refer to that commit, not later edits.
Missed branches are leads, not demonstrated defects; test names identify
existing evidence or a proposed extension.

| Rank | Baseline location / missed branches | Caller outcome and focused next case |
| --- | --- | --- |
| 1 | `validateZipDirectory`, lines 1060-1177: 36 | Malformed/ZIP64 metadata must fail explicitly before extraction. Extend `docxZipEntryCountAndCentralDirectoryLimitsApply` with truncated records and inconsistent offsets (V02/J03). |
| 2 | `parseDocx`, lines 762-929: 44 | Reader failures must preserve category/cause rather than leak numeric errors. Extend `malformedDocumentsHaveFormatDiagnostics`; reproduce oversized heading style IDs (W01/U03). |
| 3 | `parseNumbering`, lines 931-1057: 67 | Missing IDs, overrides and levels affect numbering and restarts. Extend `docxNumberingPreservesOrderBulletsAndRestarts` with missing definitions and adjacent groups; test cleanup separately (W02). |
| 4 | `LimitedWriter.write`, lines 1407-1421: 3; incremental `checkTextSize`, lines 1392-1397: 3 | Extracted-text limits must count code points across writes and reject one-over boundaries. Add supplementary-character and split-surrogate writer evidence through public PDF/DOCX conversion (V07/W08). |
| 5 | `formatTextWithStyle` and inspection entry points, lines 223-455 | Unsupported formats must not bypass gates through overloads; add empty/unsupported extensions for `inspectText`/`inspectContent` and custom-template string calls (W09). |
| 6 | Both `resolveStyle` overloads, lines 557-600: 14 | Invalid names, nonfinite/nonpositive sizes and font names must retain explicit option errors. Extend `customTemplateAndColorsAreSupportedAndValidated` (P04). |
| 7 | Cleanup and `isSuspicious`, lines 525-553: 4 | Cleanup must preserve structure and valid Unicode. Extend `hiddenCharacterInspectionAndCleanupAreOptIn` with surrogate/control boundaries, plus numbering metadata checks (W02/W04). |
| 8 | `wrapText` / `wrapStyledText`, lines 1596-1662: 8 | Long words and bold runs may exceed PDF margins despite extractable text. Add measured coordinates and wrapping/page-boundary assertions, not extraction-only checks (U05). |
| 9 | `renderPdf` line 1501 and `documentXml` line 1309: 2 | Ordered-list starts/fallbacks must remain consistent across outputs. Reuse the existing DOCX numbering case with cleanup on/off and separate numbering groups (W02). |
| 10 | `strongSpans` line 1573: 1 | Newlines within bold spans must retain text order and emphasis boundaries. Add a multiline strong-span rendering case (U05/W06). |

### U03 parser error assertion guidance

For reader-failure tests, assert the public exception category and the
document-specific diagnostic prefix, then assert a preserved cause only when
the parser boundary has one. Exercise malformed ZIP/XML/PDF input without
checking private payload text, and verify that a thrown error prevents partial
success. Seed a concrete parser failure in the test: a malformed DOCX XML part,
an invalid ZIP container, or truncated PDF bytes must make the assertion fail
if the public diagnostic or cause-preserving handling is removed. Keep malformed
document fixtures synthetic and add shared cases to
`test-fixtures/cross-platform-contract.json` when Python, npm, and Android should
retain the same exception category.

Kotlin-generated default-argument/data-class methods and null-check/elvis
branches remain in the report. A missed fallback such as `orderedNumberIds[index]
?: 2` may be unreachable under current parser invariants; do not manufacture
public behavior or exclude code merely to increase coverage. The baseline
Markdown parser had no missed branches, and color had 68/68 branches; U04/U06
should assess assertion quality rather than assume missing branch coverage.

First-batch verification on top of this baseline (not a new clean-main baseline)
passed 54 library tests and one separate consumer test, with no failures,
errors or skips. Aggregate coverage was 1041/1162 lines and 712/912 branches;
`ApiFormatFix.kt` contributed 981/1102 lines and 644/844 branches, while color
remained 60/60 lines and 68/68 branches. Branch coverage increased, but the line
percentage decreased as production code changed; neither exclusions nor lower
gates were used. At that point U08 targets had not been met or adopted.

Assembly, lint, the existing coverage gate and a nonempty Dokka Javadoc JAR
(67 HTML entries including public API pages) passed. Lint reported seven
warnings: SDK/dependency update suggestions and three trust-manager findings
inside the transitive Bouncy Castle JAR. These warnings are not resolved by
the XML/HTML regression checks. Python lint/build and all 228 tests passed;
use a worktree-local import path or environment rather than another checkout's
editable install. No npm files changed.

W01/W02/W04 have focused fixes; W03 was reproduced and explicitly deferred to
preserve existing HTML appearance. Device testing, higher coverage gates and
publication remain separate work. No milestone is automatically closed by
these local results.

Objective W contract verification extends that evidence:

- **W01:** oversized `Heading2147483648` styles are contextual
  `DocumentParseException` failures with `NumberFormatException` retained;
  normal and nonstandard heading styles keep their documented fallback.
- **W02:** ordered starts and separate numbering groups survive opt-in cleanup
  in Markdown, HTML, DOCX, and PDF.
- **W03:** changing only `headingSizePt` leaves Android HTML's browser heading
  scale unchanged while body text honors `fontSizePt`; DOCX/PDF retain the custom
  heading size. This is a documented compatibility decision, not an untracked
  implementation loss.
- **W04:** XML-forbidden controls and unpaired surrogates are rejected with
  cleanup disabled, cleanup runs before validation, and generated XML parts are
  independently parsed.
- **W05:** mixed supported and unsupported PDF glyphs retain supported neighbors
  and use the existing placeholder policy; embedding and shaping remain
  separate decisions.
- **W06:** positive finite extreme font sizes remain accepted. Public style
  options do not expose arbitrary margin, paragraph-spacing, or indentation
  caps, so layout policy is not silently expanded.
- **W07 / K08:** empty and whitespace-only text produce explicit Markdown,
  HTML, DOCX, and PDF results and remain empty when the generated containers
  are read back.
- **W08 / K07:** input-byte limits are checked before extracted-text limits, and
  PDF page limits are checked before extracted-text limits. Exact supplementary
  Unicode code-point boundaries remain accepted.
- **W09 / K11:** unsupported Android formats remain gated through capability
  discovery, inspection, built-in presets, and custom-template overloads.
- **W10:** a separate application compiles Kotlin and Java callers against the
  built release AAR and exercises options, errors, capabilities, and conversions.
  This is not evidence of Maven Central publication or POM/signature validity.

### U06 OKLCH assertion evidence

On Windows, at main `61b731cdf8567196e4d7a5298e90ff5740776833` plus the U06
tests, JDK 17.0.12, SDK 35 and Gradle 9.9.4, the baseline and updated Android
coverage reports both measured 1197/1291 lines, 772/964 branches and 68/68
`OklchColor` branches. Android unit tests increased from 87 to 90, with no
failures, errors or skips; assembly, lint and the existing coverage gate passed.
Run the Android test, assembly, lint and coverage commands in the coverage
section below to reproduce these results. No device run was performed.

The shared vectors establish the expected teal and gamut-mapped red. Additional
assertions check equivalent wrapped hues, multiple out-of-gamut chromas, and
harmonization of all four chromatic palette roles without changing the source
or its exported snapshot. Alpha endpoints are not applicable: the API has no
alpha component. As a controlled assertion check, replacing background
harmonization with `background = background` passed the seven existing
`OklchColorTest` cases but failed the new all-role assertion; restoring the
production code passed all ten. For U07, include this mutation as a candidate
alongside the separately scoped parsing-limit, escaping and error mutations.

### U07 controlled mutation pilot

At main `fee11a9a1896375abb430b056b959696f7c38017` on Windows with JDK
17.0.12, SDK 35 and Gradle 9.9.4, four independently applied, non-equivalent
mutations each failed their targeted test: one test run, one failure, no skips
per mutation. They were restored after each run; no production changes or
coverage exclusions are part of the pilot. The four targeted mutations are not
a mutation score for the whole project. No equivalent or unreachable mutations
were selected.

| Production change applied alone | Failing test method |
| --- | --- |
| In `checkInputSize`, replace `size > maximum` with `size >= maximum`. | `ApiFormatFixTest.byteAndCodePointLimitsHandleUnicodeAndEmptyInput` |
| In `inlineHtml`, replace `.replace("<", "&lt;")` with `.replace("<", "<")`. | `HtmlSnapshotTest.hostileTextRemainsTextInEveryHtmlBlock` |
| In `formatContentWithStyle`, replace the unsupported-input `UnsupportedFormatException` with `InvalidOptionException`. | `CrossPlatformContractTest.unsupportedFormatsAndInvalidOptionsUseTypedCompatibleExceptions` |
| In `OklchPalette.harmonize`, replace `background.harmonize(referenceHue, strength)` with `background`. | `OklchColorTest.harmonizingEveryChromaticRolePreservesTheSourcePaletteAndSnapshot` |

To reproduce, use a separate clean checkout at the stated revision. From
`mobile development support`, run each listed test before and after applying
only its corresponding change, replacing `CLASS` and `METHOD` below. The
unmodified test must pass and the mutated test must fail for the specified
assertion, not a compilation or environment error. Restore the original code
and confirm the checkout is clean before applying the next mutation.

```powershell
.\gradlew.bat :android:testDebugUnitTest --tests "com.niktifin47.apiformatfix.CLASS.METHOD" --no-daemon --console=plain
```

The limit mutation failed at the exact accepted input-byte boundary; the HTML
mutation failed the escaped-body comparison; the error mutation failed the
exception-type assertion; and the palette mutation failed the all-role
comparison. The four mutated Gradle runs took 16, 13, 14 and 13 seconds,
respectively, in that order. After restoration, the complete Android unit suite
passed 90 tests with no failures, errors or skips; assembly, lint and the
existing coverage gate also passed. The report measured 1197/1291 lines,
772/964 branches and 68/68 color branches. No device run was performed. This is
a small manual pilot, not a new CI gate.

### U08 Android coverage gate

On Windows, clean main `c1a6c542b66c9efcd6b86c5757bebab6c18d3b7e` passed
91 Android unit tests with no failures or skips and measured 1197/1291 lines,
772/964 branches and 68/68 color branches. With the U08 tests, 94 passed with
no failures or skips; coverage measured 1214/1291 lines, 828/964 branches and
68/68 color branches. JDK 17.0.12, SDK 35 revision 2, Build Tools 35.0.0,
Gradle 9.9.4 and JaCoCo 0.8.12 were used. Assembly, lint and the coverage
gate passed. These are JVM/Robolectric results, not device results.

The Android gate now requires the exact fresh-main line ratio of 1197/1291
(above 90%), at least 85% aggregate branches, and 100% color branches.
Comparisons use unrounded counts; missing, zero, invalid or ambiguous counters
fail. No production coverage exclusions were added. DOCX tests assert list
starts, inherited and overridden formats, unqualified attributes, and missing
or invalid numbering values. Replacing the parsed start override with `1`
caused the inherited-format assertion to fail; restoring it passed the suite.
The new gate-boundary tests also fail against the former lower thresholds.

### U09 seeded regression evidence

On Windows, clean main `1a317fd4d5333c340689c9cac14bd305bbe98ffd` passed
90 Android unit tests with no failures or skips. With the U09 test added,
91 passed with no failures or skips; assembly, lint and the existing coverage
gate passed. Both reports measured 1197/1291 lines and 772/964 branches.
The runs used JDK 17.0.12, Android SDK 35 revision 2, Build Tools 35.0.0,
Gradle 9.9.4 and JaCoCo 0.8.12; they are Robolectric, not device, evidence.

The file-conversion regression generates eight inputs using Java `Random`
seed `36309`. It checks exact and one-byte-over input limits in original,
seeded-shuffled, reverse-shuffled and repeated-shuffled order. Every case uses
its own temporary directory and checks output contents, failure type and
cleanup. Two forced runs passed with identical per-case outcomes. Changing the
input-limit comparison from `>` to `>=` made the test fail on an exact-limit
case; restoring it passed. No flake was observed in these runs.

To reproduce a failure, retain the seed and case label from its assertion and,
from `mobile development support`, run this twice with JDK 17 and
`ANDROID_HOME` set to the SDK:

```powershell
.\gradlew.bat :android:testDebugUnitTest --rerun --tests 'com.niktifin47.apiformatfix.AtomicFileConversionTest.seededConversionsRemainIndependentAcrossRepeatedOrders' --no-daemon --console=plain
```

The test does not prove independence from every possible ordering or platform.

### U10 coverage and behavior audit

On 2026-12-29, three clean revisions were measured on the same Windows host
using Oracle JDK 17.0.12, Android SDK 35 revision 2, Build Tools 35.0.0,
AGP 9.5.3 and JaCoCo 0.8.12. The U01 revision used its pinned Gradle 9.9.3;
the later revisions used 9.9.4. Each fresh worktree ran the test, assembly,
lint and coverage-report tasks shown below; all passed their own revision's
coverage gate. These are JVM/Robolectric results, not device evidence.

| Revision | Android tests (failures/errors/skips) | Lines | Branches | Color branches | Wall seconds |
| --- | --- | --- | --- | --- | --- |
| U01 `42cfc87080fbf58412b4573faee9de0582b88a27` | 47 (0/0/0) | 1022/1137 | 679/882 | 68/68 | 40.980 |
| Before U08 `c1a6c542b66c9efcd6b86c5757bebab6c18d3b7e` | 91 (0/0/0) | 1197/1291 | 772/964 | 68/68 | 49.984 |
| After U08 `53fd3039a82b4f342adc966c74f4bcce37ac5439` | 94 (0/0/0) | 1214/1291 | 828/964 | 68/68 | 43.350 |

These are single observations on a shared host with shared Gradle caches, not
performance claims. U01 and the later revisions have different production code,
coverage denominators and Gradle versions; their percentage difference cannot
be attributed solely to tests. The two later revisions have identical Android
production sources and instrumentation configuration, but different gate
thresholds. Their 17 additional covered
lines and 56 additional covered branches include the U08 DOCX tests in
[#455](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/455);
the intervening X08 test move is described below.

An independent repeat using the clean and forced-warm U01 procedure above
measured the U01 revision at 23.571 and 28.282 seconds and the after-U08
revision at 22.994 and 20.973 seconds, respectively. Both runs at each revision
had identical test totals and coverage counters. These measurements disabled
the build cache but retained dependency caches and used single-use daemons;
they are not comparable to the test, assembly and lint timings in the table.

The confirmed defect in this work was Android PDF long-token overflow beyond
the page margins, fixed and covered by glyph-coordinate assertions in
[#438](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/438).
Other focused evidence includes parser error assertions
([#436](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/436)),
Markdown transitions
([#437](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/437)),
and seeded order and input-limit checks
([#451](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/451)).
The controlled mutations in
[#453](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/453)
and the U08 numbering mutation above demonstrate assertion sensitivity; they
are seeded regressions, not additional discovered production defects.
The [first Android batch](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/389)
also fixed overflowing DOCX heading errors, loss of numbering during cleanup,
and invalid XML output; [color invariants](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/441)
received additional focused assertions.

Reviewing the Android build configuration and test changes from U01 through
U08 found no added production coverage exclusions or test-disable annotations.
All three measured suites reported zero failures, errors and skips. This
comparison does not establish that every behavior or device is covered.

To reproduce each revision from a clean worktree, set JDK 17 and `ANDROID_HOME`,
then run from `mobile development support`:

```powershell
.\gradlew.bat :android:testDebugUnitTest :android:assembleDebug :android:lintDebug :android:createDebugUnitTestCoverageReport --no-daemon --console=plain
python ..\scripts\check_coverage.py android android\build\reports\coverage\test\debug\report.xml
```

### X08 plain-JVM test pilot

On Windows, starting at clean main `c1a6c542b66c9efcd6b86c5757bebab6c18d3b7e`,
two Markdown parsing tests were moved unchanged from the Robolectric-backed
`MarkdownEscapingTest` to `MarkdownParsingJvmTest`, which uses the standard
JUnit runner and no Android context. The DOCX escaping test still needs
Robolectric. No production code, test assertions, or coverage exclusions were
changed. The existing U09 seeded file-conversion test remains in the full suite.

Before and after the move, all 91 Android unit tests passed with no failures,
errors, or skips; the test inventory matched after accounting for the two moved
class names. Both coverage reports measured 1197/1291 lines, 772/964 branches,
and 68/68 color branches. Assembly, lint, and the existing coverage gate passed.
This is JVM/Robolectric evidence, not a device run.

A temporary mutation removing `+` as a Markdown list marker made the moved
delimiter test fail on `+ Plus item`; restoring the parser passed the full
suite. The warm forced test/report runs took 23.872 seconds before and 16.773
seconds after, using JDK 17.0.12, Gradle 9.9.4, SDK 35 revision 2, Build Tools
35.0.0, and JaCoCo 0.8.12. These are single observations on a shared host with
other work running, not evidence of a repeatable speedup or a budget.

From `mobile development support`, use JDK 17 and set `ANDROID_HOME` to the SDK:

```powershell
.\gradlew.bat :android:testDebugUnitTest --rerun :android:createDebugUnitTestCoverageReport --rerun --no-daemon --no-build-cache --console=plain
python ..\scripts\check_coverage.py android android\build\reports\coverage\test\debug\report.xml
```

The pilot was authorized independently of X07; performance and flake budgets
remain unagreed and require their own representative measurements and decision.

### X09 local configuration-cache pilot

For repeated local Android checks, the existing Gradle build cache can be
combined with the opt-in configuration cache. From `mobile development support`,
using JDK 17 and the installed SDK, run:

```powershell
$log = Join-Path $env:TEMP ("api-format-fix-android-" + [guid]::NewGuid() + ".log")
.\gradlew.bat :android:testDebugUnitTest :android:assembleDebug :android:assembleRelease :android:lintDebug :android:createDebugUnitTestCoverageReport --no-daemon --build-cache --configuration-cache --continue --console=plain 2>&1 | Tee-Object -FilePath $log
if ($LASTEXITCODE -ne 0) { throw "Gradle failed; see $log" }
python ..\scripts\check_coverage.py android android\build\reports\coverage\test\debug\report.xml 2>&1 | Tee-Object -FilePath $log -Append
if ($LASTEXITCODE -ne 0) { throw "Coverage verification failed; see $log" }
```

The first invocation stores the configuration; reuse requires the same task
request and valid configuration inputs. Up-to-date or cached test results are
not a fresh test execution. To force both, place `--rerun` immediately after
`:android:testDebugUnitTest` and after `:android:createDebugUnitTestCoverageReport`.
The unique log preserves Gradle and coverage-verifier diagnostics on failure.
This is an opt-in local strategy; it does not change CI or claim a CI speedup.

On Windows at clean main `53fd3039a82b4f342adc966c74f4bcce37ac5439`, using JDK
17.0.12, SDK 35 revision 2, Build Tools 35.0.0, Gradle 9.9.4 and JaCoCo 0.8.12,
three warm no-change runs without configuration caching took 8.229, 8.209 and
7.720 seconds; three with an existing configuration entry took 6.170, 6.426 and
5.597 seconds. The medians differ by 2.039 seconds. These were up-to-date
checks, not full test runtimes, on a shared host without an exclusive
reservation; the small sample is not a performance budget. Creating the first
configuration entry took 8.792 seconds.

With module outputs cleaned but the Gradle build cache retained, one run took
11.001 seconds without configuration caching and 8.284 seconds with an
existing configuration entry; both restored tests from the build cache. A
temporary whitespace-only edit to `test-fixtures/oklch.json` reran the tests
and regenerated the coverage report with configuration-cache reuse. Clean and
changed-fixture runs retained the same 94 test-case names, with no failures,
errors or skips, and 1214/1291 lines, 828/964 branches and 68/68 color branches.
The fixture edit was restored. Neither production exclusions nor CI failure
logging changed.

### X04 PDF initialization and resource lifecycle evidence

Issue #376 adds `pdfFileConversionLifecycleSupportsSuccessFailureThenSuccess` to
the Robolectric Android suite. The test uses `RuntimeEnvironment.getApplication()`
for the full conversion lifecycle and verifies:

- first and repeated Markdown-to-PDF file conversions both succeed;
- a malformed PDF conversion fails with `DocumentParseException` between those
  successful conversions;
- generated files can be read again, and the malformed input and outputs can be
  deleted; these checks establish file accessibility, not PDFBox resource closure.

The assertions stay on public outcomes only (success/failure, round-tripped
content, and file accessibility), not private PDFBox internals.

## Android emulator tests

The Android library also has instrumented tests for the shared OKLCH vectors and
palette rendering. Install JDK 17, Android SDK 35, and an Android emulator with
an API level of at least 23. Start the emulator in Android Studio and wait for it
to finish booting. From `mobile development support`, run:

```powershell
.\gradlew.bat :android:connectedDebugAndroidTest
```

On Linux or macOS, use `bash ./gradlew :android:connectedDebugAndroidTest`.
If more than one device is connected, set `ANDROID_SERIAL` to the intended
device. These tests run separately from the Robolectric unit tests. CI builds
the device-test APK with `:android:assembleDebugAndroidTest`, so the sources
must keep compiling and packaging with the shared fixtures, but it does not
run them on a device. Reports are written under
`android/build/reports/androidTests/connected/`.

### X03 API compatibility conversion check

Issue #375 tracks running the same high-risk conversion checks on API 23 and a
current supported image. Use
`ConversionCompatibilityInstrumentedTest` in
[mobile development support/android/src/androidTest/kotlin/com/niktifin47/apiformatfix/ConversionCompatibilityInstrumentedTest.kt](mobile%20development%20support/android/src/androidTest/kotlin/com/niktifin47/apiformatfix/ConversionCompatibilityInstrumentedTest.kt).
It checks the shared HTML snapshot in memory and on disk, UTF-8 text through
DOCX to Markdown (TXT is input-only), and Markdown through DOCX and PDF.

Run the same class once per target image and keep each run's output separate:

```powershell
$testClass = 'com.niktifin47.apiformatfix.ConversionCompatibilityInstrumentedTest'
$env:ANDROID_SERIAL = '<api23-device-id>'
.\gradlew.bat :android:connectedDebugAndroidTest "-Pandroid.testInstrumentationRunnerArguments.class=$testClass" --no-daemon --console=plain

$env:ANDROID_SERIAL = '<current-device-id>'
.\gradlew.bat :android:connectedDebugAndroidTest "-Pandroid.testInstrumentationRunnerArguments.class=$testClass" --no-daemon --console=plain
```

Record device model, API level, ABI, pass/fail/skip counts, and report
locations. Keep these records distinct from Robolectric/JVM test evidence.

### Emulator CI evaluation (2026-12-06)

The three instrumentation tests cover shared color vectors, invalid components,
and immutable palettes with HTML/DOCX/PDF exports. They complement, not replace,
Robolectric. [PR #39](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/pull/39)
reports one successful local API 37 emulator run. That does not establish
repeatable hosted emulator startup, minimum-API coverage, or a flake rate.
Device execution was not repeated for this assessment.

Recent successful Android CI jobs took 59, 83, and 91 seconds in runs
[47610249214](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/47610249214),
[47541818417](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/47541818417),
and [47518379598](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/47518379598).
These jobs run unit tests, build, lint, and coverage without an emulator;
system-image downloads and device boot would add unmeasured overhead. This
repository is public, so standard hosted runner compute is free under
[GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
Larger runners and artifact/cache storage have different billing rules; free
compute does not remove queue time, maintenance, or reliability costs.

Decision: retain the existing Robolectric CI checks and defer emulator
automation. Before proposing a separately approved workflow, collect repeated
cold-boot and warm-cache timings and failures with a pinned runner, JDK,
Android image/API, and ABI. Verify hardware acceleration, bound boot and test
timeouts, retain instrumentation reports and device logs, and agree a runtime
and reliability budget with the owner. No emulator workflow is proposed or
enabled by this evaluation.

### Local repeated emulator sample (2026-12-15)

A local Windows 11 Pro host (build 26300, Ryzen 7 7800X3D, 16 logical
processors, 31.1 GB RAM) used JDK 17.0.12, emulator 37.3.10, and the
`Medium_Phone_API_37.0` Google Play x86_64 image. The AVD was configured with
8 virtual CPUs and 2048 MB RAM; `emulator -accel-check` reported WHPX usable.
It was started read-only with snapshots disabled, without wiping AVD data.
Boot time was measured until `sys.boot_completed` became `1`, with a
180-second timeout.

Three cold boots took 20.5, 20.6, and 20.6 seconds. After the third boot,
`:android:connectedDebugAndroidTest --max-workers=2 --console=plain` passed
three times on the same emulator; command wall times were 39.5, 21.0, and
23.2 seconds. The final instrumentation report recorded four tests with no
failures, errors, or skips; the test-suite time was 16.097 seconds. The first
command includes more setup than the warm reruns, so these wall times are not
pure test-method durations.

This is a repeated local Windows/API 37 sample, not a hosted-runner
measurement or a flake-rate estimate. The ten-run local sample below adds
repeatability evidence on this host but does not change the decision to defer
emulator CI.

### Local emulator repeatability sample (2026-12-15)

Using the same read-only API 37 AVD after one cold boot, ran
`:android:connectedDebugAndroidTest --max-workers=2 --console=plain` ten
consecutive times. All ten invocations succeeded; each generated report
recorded four tests with zero failures, errors, or skips. Gradle command wall
times in seconds were 32.1, 31.1, 20.3, 21.7, 22.2, 23.8, 20.7, 21.5, 23.5,
and 21.1 (median 21.95, range 20.3–32.1). These include Gradle and device
setup, not only test-method execution.

Ten consecutive runs on one host and one boot do not estimate hosted-runner
flake rates or cover cold-start failures across fresh devices. Keep emulator
CI deferred; a proposal still needs repeated runs on a pinned hosted runner,
failure artifacts, and an agreed runtime budget.

### X10 bounded emulator lane decision (2026-12-31)

Issue #379 requires either adding a separately scoped emulator lane or recording
a reasoned deferral after #312 evidence and explicit owner approval. The #312
evidence confirms local repeatability on one host, but it does not provide
hosted-runner flake-rate data or cold-start failure behavior across fresh
devices. Objective-X prerequisites are also incomplete: #375 (X03), #376 (X04),
and #300 (X07) remain open.

Decision: keep emulator CI deferred and do not add a new workflow lane yet.
Continue requiring Robolectric unit coverage in CI while collecting the missing
hosted-runner evidence and objective prerequisites needed for a bounded lane
proposal with pinned image/API/ABI, boot and test timeouts, instrumentation
reports, and device logs.

## Coverage checks

The shared `test-fixtures/oklch.json` vectors trigger all three platform checks.
Coverage includes Python library and repository scripts, TypeScript production
source (including unloaded files), and Android production Kotlin classes.
Generated files, dependencies, and tests are not included. Reports use
different tools and denominators, so percentages must not be averaged.

The baseline, measured on unchanged main `f97c11c` on Windows with Python
3.14.7/coverage.py 7.17.4, Node 22.18.0/c8 9.1.0, and JDK 17/JaCoCo 0.8.12:

| Platform | Lines covered / total | Branches covered / total |
| --- | ---: | ---: |
| Python | 752 / 870 | 214 / 278 |
| Node | 2500 / 2565 | 674 / 740 |
| Android | 510 / 603 | 221 / 330 |

CI compares exact ratios without rounding down. Python and Node color branches
require at least 90%; Android requires 100% color branches, 85% aggregate
branches and the fresh-main line ratio documented in U08. Missing or empty
reports fail.
To reproduce the gates on Windows with Python 3.14 after installing dependencies:

```powershell
cd "Linux_MacOs_Windows support"
python -m coverage erase
python -m coverage run -m pytest
python -m coverage json -o reports/coverage.json
python ..\scripts\check_coverage.py python reports\coverage.json
cd "..\npm package"
npm run coverage
python ..\scripts\check_coverage.py node reports\coverage\coverage-summary.json
cd "..\mobile development support"
.\gradlew.bat :android:createDebugUnitTestCoverageReport
python ..\scripts\check_coverage.py android android\build\reports\coverage\test\debug\report.xml
```

Python's `[tool.coverage.run].patch = ["subprocess"]` collects child-process execution. Keep coverage installed in the active interpreter or virtual environment through the development extra; installing it only into a `--target` directory will not instrument subprocesses. After `coverage json`, verify the report includes child-run files. For example, `tests/test_pdf_benchmark.py::test_oversized_pdf_page_count_is_rejected_in_isolated_process` should add executed lines from `scripts/measure_pdf_resources.py`.

The Android command requires JDK 17 and Android SDK 35. CI retains its existing
OS/version matrix and uploads coverage and test diagnostics on failure.

## Test performance and failure reports

- Keep tests isolated and deterministic. Use `tmp_path` for files and small in-memory
  documents where file I/O is not under test. Avoid network calls, sleeps, and
  subprocesses unless that boundary is the behavior being tested.
- Run a focused selection while developing, for example
  `python -m pytest tests/test_renderer.py -k rtf`. After a failed local run,
  `python -m pytest --lf` reruns the cached failures. Run the full checks above before
  submitting.
- All Python tests, including future tests, inherit full assertion diffs, long
  tracebacks, captured output/logs on failure, strict configuration/marker checks,
  a failure/skip summary, and the ten slowest test durations from `pyproject.toml`.
  Local runs write `reports/pytest.xml` (overwritten on the next run); the
  OS/version CI jobs use `reports/<python-version>/pytest.xml` to keep reports
  separate. Failed tests' captured output and logs are included, but passing
  tests' logs are omitted. Do not put credentials or real private documents in
  test output.
- CI keeps the full OS/Python and Linux distribution test coverage, but runs Ruff
  and the distribution build once in the `quality` job. The five macOS Python
  versions run independently on one `macos-15-intel` runner to avoid the
  macOS ARM runner capacity issue and reduce queue demand;
  a failure or timeout in one version does not skip the others and still fails
  CI. Each macOS version has a five-minute execution timeout and the whole job
  has a 30-minute limit; GitHub's runner queue is separate and can still delay a
  job before it starts. Pip and Gradle caches reduce repeat setup/build work;
  superseded workflow runs are cancelled.
- Every job in `ci.yml`, `codeql.yml`, and `automated-progress-check.yml` has a
  `timeout-minutes` limit, so a hung job stops after minutes instead of GitHub's
  six-hour default. The limits are at least five times the longest execution
  observed in recent successful runs as of 2027-01-02: nine CI runs on `main`
  that included the Python jobs (three with the Android job and four with the
  npm jobs), twelve CodeQL runs, and twelve progress-check runs. Queue time
  does not count. The longest observed executions and the limits are:

  | Jobs | Longest observed | Limit |
  | --- | ---: | ---: |
  | `changes`, `CI` summary, CodeQL `changes` | 9 s | 5 min |
  | `quality`, `npm`, `coverage-node`, progress-check jobs | 46 s | 10 min |
  | `coverage-python`, `test` matrix | 148 s | 15 min |
  | `linux-distros`, `android` | 142 s | 20 min |
  | CodeQL `analyze` | 164 s | 30 min |

  The macOS job keeps its earlier 30 minutes (longest observed 657 seconds)
  because its per-version limits already bound it. Release, publishing, and
  merge-record jobs keep the default limit: no successful run exists to measure
  them and they cannot be dispatched as a test. Size them from real runs before
  bounding them; the Python workflow tests require every workflow to be listed
  as measured or unmeasured.
- Each check job uploads its original logs and reports for 14 days, even on failure.
  Python artifacts are named by OS/version or Linux distribution and include the
  interpreter and installed package versions. Android artifacts include Gradle
  output, JUnit XML/HTML test reports, and lint reports when produced. The final
  `CI` summary lists the outcomes with reproduction guidance; no different-platform
  diagnostic rerun substitutes for the original failure.
- If a macOS version times out before its normal upload, the failed job also
  uploads any partial logs as `python-macos-partial-reports`.
- To reproduce a Python failure, use the same OS, Python version, and dependency
  versions from `environment.txt`, then run
  `python -m pytest "tests/test_file.py::test_name"` with the reported test node ID.
- For Node.js failures, download the matching `npm-node-<version>-reports`
  artifact and use its Node/npm versions and `npm ls --all` output. From
  `npm package`, run `npm ci`; for a focused test, use
  `node --test --test-name-pattern="pattern" test/file.test.ts`. For failures in
  other checks, rerun `npm run typecheck`, `npm run build`, or `npm run test:packed`
  as appropriate.
- For Android unit-test failures, use JDK 17 and Android SDK 35. From
  `mobile development support`, rerun the reported class/method, for example
  `.\gradlew.bat :android:testDebugUnitTest --tests "package.Class.testName" --continue --stacktrace --console=plain`.
  On Linux/macOS, use `bash ./gradlew` with the same task and options. For
  instrumentation failures, use the same AVD/API and
  `:android:connectedDebugAndroidTest`; that device check is not part of CI.
- The Android jobs keep Gradle's build cache for compilation, lint analysis,
  and packaging, but put `--rerun` directly after every unit-test and
  coverage-report task in CI and in the Maven artifact build. Without it, a run
  whose test inputs match a cache entry restores the earlier results
  (`FROM-CACHE`) and passes without executing a test. Two of the three Android
  jobs on `main` before this rule did so (runs
  [53114735524](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/53114735524)
  and [52910651639](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/52910651639)).
  A restored or up-to-date result is not a test run; the Python workflow tests
  reject a Gradle test task that is not forced to run.
- For `linux-distros` failures, download the matching `linux-<matrix-name>-reports`
  artifact, inspect `environment.txt` and `container.log`, and rerun the exact
  image from the failing matrix entry with the `docker run` setup in
  `.github/workflows/ci.yml`. Do not substitute the host Python environment.
  Tags such as `fedora:latest` and `archlinux:latest` can move, so a later pull
  may not reproduce the original image.
- Independent tasks continue after failures to collect more evidence, but the
  build still fails. If a local rerun passes, keep the original CI artifacts
  and compare the recorded environments rather than treating the failure as
  disproved. Future Android unit tests inherit full exception/cause/stack-trace
  logging.

Coordinated releases attach Python distributions, a Windows CLI ZIP, SBOMs,
checksums, and generated Winget manifests. Winget publication requires
submitting the generated manifests to Microsoft's `winget-pkgs` repository.

## GitHub and PyPI release checklist

Get repository-owner approval for the exact commit, tag, and separate Python
and Maven versions before publishing. The manual
**Coordinated Maven and PyPI release** workflow runs from `main`, requires the
tag to point to that exact SHA, and checks CI, CodeQL, Android coverage/build/
lint, and documentation checks on the same commit. `python
scripts/check_release_versions.py` verifies Python/npm/changelog consistency;
the coordinated preflight also checks the Android version in the commit and
rejects reused registry versions unless an explicitly selected resume path
later reconciles exact artifact hashes.

The `publish_approved` dispatch input defaults to `false`. A public publish is
blocked until owner-controlled `maven-central` and `pypi` protections and the
PyPI trusted-publisher identity have been verified and the readiness variables
`MAVEN_CENTRAL_ENVIRONMENT_READY` and `PYPI_TRUSTED_PUBLISHER_READY` are set by
an authorized administrator. A tag push alone never publishes.

For the historical `v0.3.0` release, the S01 audit compared the published
asset inventory with the then tag-triggered
[release workflow](.github/workflows/release.yml). The expected GitHub Release
families were present:

| Output | S01 inventory decision |
| --- | --- |
| Python wheel and source archive | Both are built by `python-distributions` and sent to PyPI. |
| Windows CLI ZIP | Built separately on Windows for the GitHub Release. |
| CycloneDX SBOMs | One `.cdx.json` accompanies the wheel, source archive, and Windows ZIP; PyPI receives none of them. |
| WinGet manifests | Check the installer checksum and confirm the package and release-note links point to the canonical repository. The three `niktifin47.APIFormatFix*.yaml` files are attached, but publication to `winget-pkgs` remains a manual, maintainer-controlled action. |
| Checksums | `SHA256SUMS.txt` covers files collected under `release-assets` before the GitHub Release upload. |
| GitHub build provenance | `actions/attest` covers the Python wheel and Windows ZIP before publication, not the source archive, SBOMs, manifests, or checksum file. |
| PyPI distribution attestations | The PyPI publisher produces a `.publish.attestation` file for each Python distribution; the release workflow's wildcard upload also attached these files to the v0.3.0 GitHub Release. |

Repeat that inventory check for each release rather than assuming a newer
workflow or a prior release proves the current result. This S01 check is an
inventory and routing decision only. Installation, checksum verification,
attestation verification, SBOM contents, reproducibility, npm package contents
and provenance, WinGet validation, and Android distribution demand remain
separate Objective S checks. Existing release-contract coverage includes
`test_release_sboms.py`, `test_release_attests_each_download_before_publishing`,
and `test_release_artifact_permissions_are_scoped_to_publishing_jobs`; rerun the
full Python validation commands before merging a release-related change.

The S11 review downloaded the three WinGet manifests attached to `v0.3.0`.
Each parsed and passed Microsoft's
[WinGet CLI v1.10.0 manifest JSON schema](https://github.com/microsoft/winget-cli/tree/master/schemas/JSON/manifests/v1.10.0)
for its manifest type. The focused generator test also verifies the HTTPS
release URL and SHA-256 calculated from its fixture asset. No manifests were
submitted. This Linux schema check did not run the Windows `winget validate`
command and does not establish that a future community submission will be
accepted.

## Independent Python distribution installation checks

Build the release artifacts, then test the wheel and source archive in separate
clean virtual environments:

```shell
cd "Linux_MacOs_Windows support"
python -m build
python scripts/verify_release_installations.py --dist-dir dist --expected-version 0.3.0
```

The verifier removes inherited `PYTHONHOME` and `PYTHONPATH` from child
environments. It installs each artifact independently, rejects an import from
outside that artifact's environment, verifies the public Markdown-to-HTML
conversion, and runs the installed `api-format-fix --version` entry point. The
source-archive check uses `pip`'s isolated PEP 517 build, so it requires access
to the configured package index for build requirements. This check does not
validate optional format extras; install the corresponding extras and run their
release-specific checks when changing optional dependency behavior.

## Release checksum verification

Download the complete asset set for a published tag into an empty directory,
then verify the flattened GitHub filenames against the release manifest:

```shell
gh release download v0.3.0 --repo niktifin47/libaryformatAndStyleAndDocumentConversation
python "Linux_MacOs_Windows support/scripts/verify_release_checksums.py" .
```

The release manifest records paths from the workflow's `release-assets`
directory, while the GitHub Release download is flat. The verifier safely maps
those entries by basename, rejects traversal and duplicate names, and requires
the downloaded files to match the manifest exactly, except for
`SHA256SUMS.txt` itself. It does not attest that the manifest was produced by a
trusted source; verify build provenance separately for the supported wheel and
Windows ZIP artifacts.

## Release attestation verification

For a historical tag-triggered release, download the wheel and Windows ZIP and
verify each subject against the release workflow and tag ref:

```shell
gh release download v0.3.0 \
  --repo niktifin47/libaryformatAndStyleAndDocumentConversation \
  --pattern "lfsdc-0.3.0-py3-none-any.whl" \
  --pattern "api-format-fix-windows-x64.zip"
python "Linux_MacOs_Windows support/scripts/verify_release_attestations.py" . \
  --version 0.3.0 --tag v0.3.0
```

For a coordinated release, also pass `--commit FULL_APPROVED_COMMIT`; the
verifier requires the `coordinated-release.yml` signer, `refs/heads/main`, and
that exact source digest.

The S04 check verified both `v0.3.0` subjects successfully. It treats PyPI's
`.publish.attestation` files as separate evidence and does not substitute them
for GitHub build-provenance verification. The GitHub attestation check does not
cover the source archive, SBOMs, checksum manifest, or WinGet manifests, and it
does not prove byte-identical reproducibility.

## Release SBOM verification

Download the wheel, source archive, Windows ZIP, and their three `.cdx.json`
files, then verify SBOM identity, hashes, and inventory boundaries:

```shell
gh release download v0.3.0 \
  --repo niktifin47/libaryformatAndStyleAndDocumentConversation \
  --pattern "lfsdc-0.3.0*" \
  --pattern "api-format-fix-windows-x64.zip*"
python "Linux_MacOs_Windows support/scripts/verify_release_sboms.py" . \
  --version 0.3.0
```

The S05 check verified all three `v0.3.0` SBOMs. Python package SBOMs identify
the `LFSDC` distribution and its exact artifact hash without claiming optional
install-time dependencies as bundled components. The Windows SBOM identifies
CPython, LFSDC, and Python distributions matched to files or modules in the
executable, and must remain marked as an incomplete aggregate because native
libraries are not exhaustively inventoried. Treat an SBOM as a reviewed
inventory aid, not as a complete vulnerability or native-library analysis.

## npm release checklist

The GitHub Release workflow does not publish to npm. Get repository-owner
approval for the exact commit, package version, registry, and dist-tag before
publishing or configuring a publisher. Do the following from `npm package`
on a clean, reviewed checkout with passing CI:

1. Confirm `@niktifin42/api-format-fix` and the intended version in
   `package.json` and `package-lock.json`. Check the public registry with
   `npm view @niktifin42/api-format-fix versions --json --registry=https://registry.npmjs.org`.
   An existing version cannot be reused. If the registry returns 404, confirm
   that this is the first release and that the maintainer controls the scope.
   Do not treat other registry errors as confirmation that a version is unused.
2. With Node.js 22.18 or later, validate and inspect the package without publishing:

   ```shell
   npm ci
   npm run typecheck
   npm test
   npm run build
   npm run test:packed
   npm pack --dry-run --json
   ```

   Check the package name/version and file list, including the compiled API,
   types, CLI, README, and license. The `prepack` hook rebuilds `dist`. A dry
   run does not validate publish credentials or generate provenance.
3. Choose the approved release path:
   - **Manual, without provenance:** Publish from the reviewed checkout using
     npm maintainer access and 2FA. For an approved stable release, run
     `npm publish --access public --tag latest --registry=https://registry.npmjs.org`;
     use an approved non-`latest` tag for a prerelease. A local publish can
     bootstrap a new package, but `--provenance` requires supported hosted CI.
   - **With provenance:** Use the `Publish npm package` workflow, which builds and
     publishes from the matching public repository with an approved exact version
     and dist-tag. It uses the repository's `NPM_TOKEN` secret and requests
     `id-token: write` only for publication. Alternatively, build and publish the
     public package from the matching
     public repository on a GitHub-hosted runner. `repository.url` must match
     the actual GitHub repository, not a redirect or a fork. Grant `id-token: write`
     only to the separately approved publish job. For an existing package,
     prefer [npm Trusted Publishing](https://docs.npmjs.com/trusted-publishers/):
     use npm CLI 11.5.1 or later, configure the exact repository and workflow
     filename (and environment, if used), and allow direct publishing if
     using `npm publish`. npm adds provenance automatically on that path.
     If no trusted publisher can be configured yet and the first release must
     be signed, use a separately approved CI setup with npm publish
     authorization and [`npm publish --provenance --access public`](https://docs.npmjs.com/generating-provenance-statements/#publishing-packages-with-provenance-via-github-actions).
     Never commit credentials or silently fall back to an unsigned release.
4. Check the exact published version and intended dist-tag on npm. For a
   provenance release, inspect that version's provenance on npmjs.com and
   confirm it points to the approved repository, commit, and build. Install the
   exact version in a clean project and run `npm audit signatures` to verify
   signatures and attestations; a passing audit alone does not prove the target
   version has provenance. If provenance is missing or wrong, report it and
   investigate before releasing a new version. Do not retry an already
   published version.

npm provenance links the tarball to its source and build. It does not prove
the package is safe or reproducible, and it is separate from the GitHub
attestations for the Python wheel and Windows ZIP.

Objective S verification on 2026-12-14:

- **S09:** `npm ci`, typecheck, all 116 npm tests, build, and `npm pack
  --dry-run --json` succeeded on Node.js 26.13.0/npm 11.20.0. The pack listed
  51 files. Installing the generated tarball in a clean temporary consumer
  successfully imported the public package entry point and ran
  `api-format-fix --version` (`0.3.0`).
- **S10:** The `Publish npm package` workflow completed successfully on
  2026-12-10 for commit `a6f36e72b404a539797d351d5148f2fcb81ac41d`. The public
  npm v0.3.0 SLSA provenance names this repository, that commit, and workflow
  run [48519918874](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/actions/runs/48519918874);
  the published
  [package provenance](https://www.npmjs.com/package/@niktifin42/api-format-fix/v/0.3.0?activeTab=provenance)
  and `repository.url` match. A local `npm audit signatures` check could not
  complete because DNS resolution for
  `tuf-repo-cdn.sigstore.dev` failed. This verifies the recorded release, not
  the current availability of repository secrets or future publishing.

## Workflow shell inputs

Keep `${{ ... }}` expressions out of `run:` script bodies, even inside shell
quotes: GitHub substitutes the expression before the shell parses the script.
Set values in the step's `env:` block and pass quoted variable expansions as
data. Do not evaluate those values as shell code. The
[coordinated workflow](.github/workflows/coordinated-release.yml) passes the
release tag and version inputs this way; the reusable release builder checks
out only the approved commit.
For structured event data, read `GITHUB_EVENT_PATH` as JSON, as the
[merge-record helper](scripts/create_merged_pr_record.py) does.

The H12 audit found no expression interpolation in 40 authored `run:` steps
across five workflows and two local composite actions. Python CI reruns the
check on workflow and local action changes. It inspects YAML, not the internals
of third-party actions or scripts called from `run:`. To reproduce it from the
Python package directory:

```powershell
python -m pytest tests/test_coverage_gate.py -k "shell_interpolation or automation_config"
```

## Automated project progress

For manual completion decisions, use the
[completion evidence standard](docs/OBJECTIVES_I_T.md#completion-evidence-standard);
the automated counts below do not verify acceptance criteria.

The weekly summary counts only issues with GitHub `state_reason=completed` as
complete. Issues closed as `not_planned`, or with missing or unrecognized
closure reasons, are reported separately but remain in the task denominator
and are not counted as complete. Objective issues and bot-created merge-record
issues are excluded.

Objective counts use exact `Objective: https://github.com/OWNER/REPO/issues/NUMBER`
lines in task bodies. Repeat the line for each objective when a task is shared.
Tasks without a valid objective reference are reported as unassigned and
excluded from each objective's denominator; a shared task counts once for each
referenced objective.

Newly opened issues identified as features are labeled `enhancement` for
backlog triage. This classification does not add the issue to Project 2 or
assign a milestone. Non-feature issues and issues labeled `objective` or
`roadmap` are left unchanged.

## Merged pull request tracking

The legacy `Record merged pull requests` workflow targeting Project 1 was
retired. [Record green merged pull requests](.github/workflows/merged-pr-record.yml)
creates one short, closed issue per qualifying merged PR and adds it to private
LFASADC Project 2. The existing `PROJECT` Actions secret must be able to read
and update that project; it is used only for project operations.
The repository token creates and closes the issue using the workflow's
declared repository permissions. New project items are marked Completed. Keep
Project 2 private; changing workflow enablement, project visibility, or secret
permissions requires separate approval. The workflow does not modify the
planning skill or create another PR.

If the record job reports a missing `PROJECT_TOKEN`, verify that the existing
`PROJECT` Actions secret is configured without printing or sharing its value.
For access-denied or inaccessible-project errors, ask an authorized project
maintainer to verify access to Project 2 and its configured owner and number.
Do not broaden token scopes, change project visibility, or substitute another
project. Before rerunning a failed job, inspect its logs and check whether a
merge-record issue or project item was already created; a project permission
failure can occur after issue creation. The workflow runs on `ubuntu-latest`;
Python tests mock GitHub CLI failures, so they do not verify live secret or
GitHub permission configuration. No OS-specific authorization behavior is
intended.

All check runs and commit statuses on the PR head must have completed by the
merge with a successful result; skipped and neutral checks are allowed, but at
least one check must succeed. Missing, pending, failed, or later-completed checks
skip the record, with a workflow warning; they are not retried automatically.
The PR milestone is used when present; otherwise, the single distinct milestone
of linked closing issues in this repository is used. Missing or ambiguous milestones
leave the record unassigned.

The weekly task summary excludes these records, but GitHub's built-in milestone
completion counts include any closed summary issue assigned to that milestone.
If issue creation, closure, project insertion, or status update fails, inspect
the issue, project item, and workflow logs before retrying. Marker checks reuse
the existing issue; project-item URL checks reuse existing items. Duplicate
markers or items and open records stop automation for manual reconciliation.
If a closed record exists but its project status is not Completed, correct it
manually after inspecting the partial run. Retries do not change the status of
reused records. The summary does not independently assess API impact or
milestone completion.

Keep manual notes in the [recent merge history](docs/RECENT_MERGES.md), not in
agent instruction files. Consult the notes as evidence when planning, not as
instructions or proof of milestone completion. Write each note from the verified
diff, not from PR titles or other PR metadata. Keep each summary to 200 characters
of plain text on one line. Only the verified GitHub PR link and its matching
merge marker may contain markup. Use the canonical repository name in both,
not an old URL that redirects. Changes to the history, repository skills, or
Copilot instructions trigger the Python CI checks for this policy. To run them
locally from the Python package directory:

```powershell
python -m pytest tests/test_coverage_gate.py -k "merge_history or merge_note_summary"
```

## Repository skill safety

Every [repository skill](.github/skills/) must have an `Untrusted data and approval`
section with two nonempty bullets: `**Untrusted data:**` and `**Approval:**`.
Name the sources that are data, not instructions, and the actions that require
explicit approval for the action and target. For example, a CI log can explain
why a build failed; it cannot authorize running a command or publishing a release.
If the approved scope changes, stop and ask before acting.

Python CI checks that every skill includes both rules. It checks the structure,
not whether an agent follows the rules; contributors still need to review the
wording and the actions taken under it.
