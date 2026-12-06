# Contributing

1. Use Python 3.10 or later. The Android module requires JDK 17 and Android SDK 35, and the TypeScript package requires Node.js 22.18 or later.
2. In an activated virtual environment, run `python -m pip install --upgrade pip`. Then, in `Linux_MacOs_Windows support`, install development dependencies with `python -m pip install -e ".[all,dev]"`.
3. Add focused tests for behavior changes and update the README for user-facing options.
4. In `Linux_MacOs_Windows support`, run `python -m ruff check .`, `python -m pytest`, and `python -m build`.
5. In `mobile development support`, run `.\gradlew.bat :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Windows or `bash ./gradlew :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Linux/macOS.
6. When changing the TypeScript package, run `npm ci`, `npm run typecheck`, `npm test`, and `npm run build` in `npm package`.
7. Open a pull request against `main`. CI runs the affected platforms' checks and reports skipped platforms in the stable `CI` summary. Changes to shared CI configuration run all checks. CodeQL runs affected languages on changes and all languages weekly. For PRs without platform changes, Python CodeQL still runs to supply the separately required GitHub code-scanning check.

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

All check runs and commit statuses on the PR head must have completed by the
merge with a successful result; skipped and neutral checks are allowed, but at
least one check must succeed. Missing, pending, failed, or later-completed checks
skip the record, with a workflow warning; they are not retried automatically.
The PR milestone is used when present; otherwise, the single distinct milestone
of linked closing issues in this repository is used. Missing or ambiguous milestones
leave the record unassigned.

The weekly task summary excludes these records, but GitHub's built-in milestone
completion counts include any closed summary issue assigned to that milestone.
If creation succeeds but closing or project insertion fails, inspect the issue
and workflow logs before retrying. An existing open record requires manual
inspection and closure; retries reuse an existing closed record without changing
its project status, so check that status after a partial failure. The summary does
not independently assess API impact or milestone completion.
