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
