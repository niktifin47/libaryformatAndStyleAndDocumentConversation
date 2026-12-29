# Runnable public API examples

Each example converts Markdown to HTML with the `friendly` preset, queries format
capabilities, and verifies that exceeding an input limit produces the platform's
resource-limit error. These conversions do not require optional PDF libraries
or write output files.

Run the commands from the repository root. Each block assumes a fresh shell.

## Python

With Python 3.10 or newer, install the checkout into your active environment and
run [the example](../Linux_MacOs_Windows%20support/examples/public_api.py):

```sh
python -m pip install -e "./Linux_MacOs_Windows support"
python "Linux_MacOs_Windows support/examples/public_api.py"
```

## npm

With Node.js 22.18 or newer, run
[the TypeScript example](../npm%20package/examples/public-api.ts). It imports
the public package name and is type-checked against the generated declarations.

```sh
cd "npm package"
npm ci
npm run build
npm exec -- tsc -p examples/tsconfig.json
node examples/public-api.ts
```

## Android

[The Kotlin example](../mobile%20development%20support/android/src/test/kotlin/com/niktifin47/examples/PublicApiExampleTest.kt)
runs as a JVM unit test using the Android Gradle plugin and SDK. The conversion
code itself needs no `Context` or emulator. See [Android integration](ANDROID_INTEGRATION.md)
for the toolchain and application setup.

```sh
cd "mobile development support"
./gradlew :android:testDebugUnitTest --tests com.niktifin47.examples.PublicApiExampleTest
```

On Windows PowerShell use `.\gradlew.bat` in place of `./gradlew`. Gradle records
the sample's output in `android/build/test-results/testDebugUnitTest/`.

CI runs the same files in the Python and npm matrices and the Android unit-test
suite. The Android release-AAR consumer also compiles and runs the Kotlin
example against the built library. See the
[generated API reference](API_REFERENCE.md) for related methods.

## Built-package audit

On 2026-12-29, the examples were checked on Windows against checkout
`a6ca0cea9c11844d1bbde3ecfb5706f168b0ad80`, rather than published registry
packages. The Python example ran with Python 3.14 from a wheel installed in a
fresh virtual environment. The npm example type-checked and ran with Node 26
against the built package's public exports and generated declarations; the
separate `npm run test:packed` check installed the packed tarball in a temporary
consumer and verified its exports, conversion, and CLI. The exact TypeScript
example was not run from that packed consumer. With JDK 17, the Android
example passed as a JVM test in the separate release-AAR consumer.

To repeat the wheel check in PowerShell from the repository root:

```powershell
$audit = Join-Path $env:TEMP ("api-format-fix-example-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $audit | Out-Null
python -m build --wheel --outdir "$audit\dist" "Linux_MacOs_Windows support"
python -m venv "$audit\venv"
$wheel = (Get-ChildItem "$audit\dist" -Filter *.whl).FullName
& "$audit\venv\Scripts\python.exe" -m pip install --no-deps $wheel
& "$audit\venv\Scripts\python.exe" -c "import api_format_fix; print(api_format_fix.__file__)"
& "$audit\venv\Scripts\python.exe" "Linux_MacOs_Windows support\examples\public_api.py"
```

For Android, build the release AAR before running the example against it:

```powershell
cd "mobile development support"
.\gradlew.bat :android:assembleRelease
.\gradlew.bat -p .\consumer-aar :app:testDebugUnitTest --tests com.niktifin47.examples.PublicApiExampleTest
```

Each example checks capabilities, a successful Markdown-to-HTML conversion,
and rejection with a four-byte input limit. It does not test the exact input
limit boundary; the Python, npm, and Android renderer tests separately cover
two-byte UTF-8 input at limits of two and one byte. These checks do not verify
all formats, optional dependencies, published packages, or Android device
behavior. No compatibility change was indicated by this sample.
