# Contributing

1. Use Python 3.10 or later. The Android module requires JDK 17 and Android SDK 35, and the TypeScript package requires Node.js 22.18 or later.
2. In an activated virtual environment, run `python -m pip install --upgrade pip`. Then, in `Linux_MacOs_Windows support`, install development dependencies with `python -m pip install -e ".[all,dev]"`.
3. Add focused tests for behavior changes and update the README for user-facing options.
4. In `Linux_MacOs_Windows support`, run `python -m ruff check .`, `python -m pytest`, and `python -m build`.
5. In `mobile development support`, run `.\gradlew.bat :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Windows or `bash ./gradlew :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Linux/macOS.
6. When changing the TypeScript package, run `npm ci`, `npm run typecheck`, `npm test`, and `npm run build` in `npm package`.
7. Open a pull request against `main`. CI runs the affected platforms' checks and reports skipped platforms in the stable `CI` summary. Changes to shared CI configuration run all checks. CodeQL runs affected languages on changes and all languages weekly. For PRs without platform changes, Python CodeQL still runs to supply the separately required GitHub code-scanning check.

The npm coverage-tool chain previously resolved vulnerable `glob@7.2.3`
through `c8` and `test-exclude` (GHSA-c6wh-w8c3-cv3g, affecting `glob` through
14.0.5). It is development-only; the production-only audit found no
vulnerabilities. The lockfile now uses `c8@12.0.0` with scoped overrides to
`glob@14.0.6` and `minimatch@11.0.10`. Keep the overrides until upstream
dependency ranges include patched versions, and verify changes with `npm audit`
and `npm run coverage`. This dev-tooling update introduces no platform-specific
behavior.

Document input is untrusted. Keep output escaping and explicit optional-dependency errors intact.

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
device. These tests run separately from the Robolectric unit tests and are not
currently run by CI. Reports are written under
`android/build/reports/androidTests/connected/`.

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

CI compares exact ratios without rounding down, and requires at least 90%
branch coverage in each new color implementation. Missing or empty reports fail.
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
  versions run independently on one macOS runner to reduce runner queue demand;
  a failure or timeout in one version does not skip the others and still fails
  CI. Each macOS version has a three-minute execution timeout and the whole job
  has a 20-minute limit; GitHub's runner queue is separate and can still delay a
  job before it starts. Pip and Gradle caches reduce repeat setup/build work;
  superseded workflow runs are cancelled.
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
  For Android, add `--continue --stacktrace --console=plain` to the Gradle command
  above. Independent tasks continue after failures to collect more evidence, but
  the build still fails. Future Android unit tests inherit full
  exception/cause/stack-trace logging.

Tagged releases attach Python distributions, a Windows CLI ZIP, and generated Winget manifests. Winget publication requires submitting the generated manifests to Microsoft's `winget-pkgs` repository.

## Automated project progress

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

The former `Record merged pull requests` workflow is disabled. `Record green
merged pull requests` instead creates one short, closed issue per merged PR and
adds it to private LFASADC Project 2. The existing `PROJECT` Actions secret must
be able to read and update that project; it is used only for project operations.
The repository token creates and closes the issue using the workflow's
declared repository permissions. New project items are marked Completed. Keep
the legacy workflow disabled and Project 2 private; changing workflow
enablement, project visibility, or secret permissions requires separate
approval. The workflow does not modify the planning skill or create another PR.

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

The disabled legacy workflow's summary script skips bot comments and planning
skill entries when their markers already exist, and reuses an open bot PR for
the summary branch. It stops if a summary branch exists without a PR or its PR
is closed while the skill entry is missing. Inspect the comment, branch, PR,
and skill entry before manual recovery; do not overwrite or delete a branch as
an automatic retry.
