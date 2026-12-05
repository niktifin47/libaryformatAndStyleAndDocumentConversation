# Contributing

1. Use Python 3.10 or later. The Android module requires JDK 17 and Android SDK 35, and the TypeScript package requires Node.js 22.18 or later.
2. In `Linux_MacOs_Windows support`, install Python development dependencies with `python -m pip install -e ".[all,dev]"`.
3. Add focused tests for behavior changes and update the README for user-facing options.
4. In `Linux_MacOs_Windows support`, run `python -m ruff check .`, `python -m pytest`, and `python -m build`.
5. In `mobile development support`, run `.\gradlew.bat :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Windows or `bash ./gradlew :android:testDebugUnitTest :android:assembleDebug :android:lintDebug` on Linux/macOS.
6. When changing the TypeScript package, run `npm ci`, `npm run typecheck`, `npm test`, and `npm run build` in `npm package`.
7. Open a pull request against `main`. CI runs the affected platforms' checks and reports skipped platforms in the stable `CI` summary. Changes to shared CI configuration run all checks. CodeQL runs affected languages on changes and all languages weekly. For PRs without platform changes, Python CodeQL still runs to supply the separately required GitHub code-scanning check.

Document input is untrusted. Keep output escaping and explicit optional-dependency errors intact.

## Local Linux VM tests over OpenSSH

The local Ubuntu, Fedora, and Arch Linux VMs can run the Python and TypeScript
checks without changing GitHub Actions. Install OpenSSH client tools and Python
3.10 or later on the host. On each VM, install Python with pip/venv, Node.js
22.18 or later, npm, and tar using the distribution's package manager.
Run tests as a regular user, not root.
The VMs must be installed to disk, not running from a live installer ISO.

After configuring SSH, the dependency setup script supports apt, dnf, and
pacman. For example, to prepare an installed Fedora VM:

```powershell
scp -F "$HOME\.ssh\api-format-fix-testing.conf" scripts\setup-remote-test.sh format-test-fedora:setup-remote-test.sh
ssh -t -F "$HOME\.ssh\api-format-fix-testing.conf" format-test-fedora 'sudo bash ~/setup-remote-test.sh'
```

This installs packages but does not partition disks or modify package sources.
Resolve stale installer-CD sources before running apt. On Arch, keep the system
fully updated with its normal upgrade procedure before installing packages.

Create a dedicated SSH key outside the repository and add its public key to
each VM's `~/.ssh/authorized_keys`. Keep private keys and passwords out of the
repository. Configure `~/.ssh/api-format-fix-testing.conf` with these aliases:

| Alias | Host | Forwarded port |
| --- | --- | --- |
| `format-test-ubuntu` | `127.0.0.1` | `2222` |
| `format-test-fedora` | `127.0.0.1` | `2224` |
| `format-test-arch` | `127.0.0.1` | `2223` |

For each alias, set `HostName`, `Port`, `User`, `IdentityFile`,
`IdentitiesOnly yes`, and a dedicated `UserKnownHostsFile`. Verify the VM host
key on the first connection; subsequent test runs enforce strict host-key
checking and password-free authentication. Test a connection with:

```powershell
ssh -F "$HOME\.ssh\api-format-fix-testing.conf" -o BatchMode=yes format-test-ubuntu
```

From the repository root, run all three VMs in parallel or select one:

```powershell
python scripts\remote_test.py
python scripts\remote_test.py --targets ubuntu
```

Use `--ssh-config PATH` to supply another SSH configuration. The runner copies
the current tracked and non-ignored untracked worktree files, including local
edits but not `.git`, ignored dependencies, or ignored credentials. It creates
an isolated checkout and virtual environment per run under
`~/api-format-fix-tests/runs/` on each VM. Pip and npm retain their normal
per-user download caches. Remote checkouts are retained for debugging; remove
individual old run directories when they are no longer needed.

Each VM runs `python -m ruff check .`, `python -m pytest`, and `python -m build`
in the Python package, plus `npm ci`, `npm run typecheck`, `npm test`, and
`npm run build` in the TypeScript package. Independent checks and VMs continue
after failures, but any failure makes the runner exit nonzero. Reports are
downloaded to `reports/remote-testing/<run>/<distro>/`, including transport logs,
per-check logs, exit codes, Python JUnit XML, distributions, and interpreter and
dependency versions. Use `--reports PATH` to change the local report directory.
Android and Python version matrices remain separate from these VM checks.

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

## Merged pull request tracking

The former `Record merged pull requests` workflow is disabled. `Record green
merged pull requests` instead creates one short, closed issue per merged PR and
adds it to the private LFASADC project. It requires the existing `PROJECT`
Actions secret to have access to that project; the repository token creates the
issue. New project items are marked Completed. It does not modify the planning
skill or create another PR.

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
