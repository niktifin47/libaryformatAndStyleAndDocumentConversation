# Android packaging and local integration

The Android library can be included as a local Gradle module. Maven Central
publishing is configured for `io.github.niktifin47:LFASADC-android:0.1`, but
the configuration alone does not make the dependency available.

## Distribution status

On 2026-12-11, Maven Central returned HTTP 404 for the configured version's
[POM](https://repo.maven.apache.org/maven2/io/github/niktifin47/LFASADC-android/0.1/LFASADC-android-0.1.pom)
and [AAR](https://repo.maven.apache.org/maven2/io/github/niktifin47/LFASADC-android/0.1/LFASADC-android-0.1.aar).
The version was therefore not publicly resolvable at that time.

The [owner's Objective Y request](https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation/issues/354)
asks for a coordinated Maven and PyPI release. On 2026-12-14, a
[search of public issue titles and bodies](https://github.com/search?q=repo%3Aniktifin47%2FlibaryformatAndStyleAndDocumentConversation%20is%3Aissue%20android%20-author%3Aniktifin47&type=issues)
for `android`, excluding issues authored by the owner, returned no matches.
This is no evidence of external demand in issue titles or bodies; it does not
measure comments, other channels, or downstream use. The owner request records
release intent, not independent consumer demand.

On the same date, the owner reported that the namespace is verified in the
Central Portal and that no `0.1` deployment exists. These portal details were
not independently verified by the public repository check.

Keep these states distinct when assessing a release:

- **Configured:** The Gradle publication, coordinated manual workflow, and
  artifact-validation path exist. This does not verify namespace ownership or
  prove an upload occurred. Publishing remains blocked until the protected
  environments and readiness settings are independently approved.
- **Staged:** A deployment appears in the Central Portal but has not been
  published. It may still be validating or awaiting action.
- **Published:** The Central Portal reports the deployment as published.
  Public repository propagation may still be pending.
- **Available:** The exact POM and AAR are accessible from Maven Central and a
  clean Android consumer resolves them successfully.

Before a release, confirm namespace verification and any deployment status in
the Central Portal. A public 404 does not prove that no deployment exists. Do
not include credentials or private keys in the record. The coordinator accepts
separate Python and Maven versions and checks a full commit SHA plus an existing
Python release tag pointing at that SHA; pushing a tag alone does not publish.
The Android publication configuration includes a sources JAR
(`SourcesJar.Sources()`) in
[build.gradle.kts](../mobile%20development%20support/android/build.gradle.kts).
Local source inclusion also remains supported regardless of a future Maven
release. The S12 demand review found no external issue request to change that
decision, so neither the source-inclusion behavior nor the publication
configuration is changed here.

## Maven Central

Once version `0.1` is available and verified, add `google()` and
`mavenCentral()` to the application's dependency repositories, then add:

```kotlin
dependencies {
    implementation("io.github.niktifin47:LFASADC-android:0.1")
}
```

The Android API package remains `com.niktifin47.apiformatfix`. PDFBox Android is
declared as a transitive dependency.

## Add the local module

Use a tested source revision (commit SHA or tag) as a sibling checkout or Git
submodule. The current module uses JDK 17, the
[pinned Gradle wrapper](../mobile%20development%20support/gradle/wrapper/gradle-wrapper.properties),
Android Gradle Plugin 9.5.3 with built-in Kotlin, `compileSdk` 35, `minSdk` 23, and AndroidX.
Use a compatible application toolchain with Android SDK Platform 35 and
Build Tools 35.0.0 installed. The application's `minSdk` must be at least 23.

For a toolkit checkout adjacent to the application project, add to the app's
root `settings.gradle.kts`:

```kotlin
include(":api-format-fix")
project(":api-format-fix").projectDir =
    file("../document-format-toolkit/mobile development support/android")
```

Adjust the path to your actual checkout. Make `google()`, `mavenCentral()`, and
`gradlePluginPortal()` available for plugin resolution, and make `google()` and
`mavenCentral()` available for dependencies, as in
[the toolkit settings](../mobile%20development%20support/settings.gradle.kts).
Declare the library plugin alongside the application plugin at the same version
in the application's root `build.gradle.kts` (omit if centrally declared already):

```kotlin
plugins {
    id("com.android.library") version "9.5.3" apply false
}
```

Set `android.useAndroidX=true` in the application's `gradle.properties` and add
the project dependency in `app/build.gradle.kts`:

```kotlin
dependencies {
    implementation(project(":api-format-fix"))
}
```

Call `ApiFormatFix` from `com.niktifin47.apiformatfix`. For example:

```kotlin
import com.niktifin47.apiformatfix.ApiFormatFix

val html = ApiFormatFix.formatText("# Note", "md", "html")
```

Build with `./gradlew :app:assembleDebug` from the application project. To
run the toolkit's own tests, use its separate `mobile development support`
Gradle build; those tests use the toolkit's shared fixtures.

To verify dependency wiring, run
`./gradlew :app:dependencyInsight --dependency pdfbox-android --configuration debugRuntimeClasspath`.
The report should show `pdfbox-android` arriving through `project ':api-format-fix'`.

## PDF fonts on Android 6.0

On API 23, PDFBox's system-font reader can recurse until the stack overflows.
The toolkit initializes the standard PDF fonts with PDFBox's bundled fallback
on that API level only. It restores the previous font-load setting immediately,
but PDFBox caches its font provider for the process. Applications that also use
PDFBox directly can therefore see different substitutions for non-embedded
fonts. API 24 and later keep the normal font-loading behavior.

## File conversion

`ApiFormatFix.formatFile(context, inputFile, outputFile)` infers input and
output formats from the filenames. It converts in memory, writes a temporary
sibling file, closes it, then renames it over the destination. A read,
conversion, write, close, or rename failure leaves an existing destination
unchanged; temporary-file cleanup failures are attached to the original error.
Input and output may name the same file.

The rename is atomic on filesystems that provide Android's same-directory
`rename` semantics. This is not a crash-durability guarantee: data and directory
entries are not explicitly synced. Replacing a file does not preserve its
permissions or other metadata, and replaces a destination symlink itself.
Callers must choose trusted paths and writable directories, protect temporary
files and handle `IOException`. Files are buffered in memory; when
`ResourceLimits.maxInputBytes` is set, the reader consumes at most one byte
beyond that limit to detect oversized input. It is not a CPU or memory sandbox.

## Local module considerations

- The [Android module](../mobile%20development%20support/android/build.gradle.kts)
  is already an `com.android.library` project and declares `pdfbox-android`
  as a Gradle dependency. A project dependency preserves variant matching and
  transitive dependency metadata without adding an artifact repository.
- [CI](../.github/workflows/ci.yml) builds the AAR and runs Android tests and lint.
  That verifies the library build; it does not make the AAR a release. A loose
  AAR would need manual dependency and version management.
- Source inclusion does not require waiting for a Maven Central release.

## Reproducible consumer check (X01)

The [minimal consumer](../mobile%20development%20support/consumer) is a separate
Gradle application build, not another library unit-test source set. It includes
the library as `:api-format-fix`, sets `minSdk` 23, and declares no direct PDFBox
dependency. From `mobile development support`, with JDK 17 and SDK 35 configured:

```powershell
.\gradlew.bat -p .\consumer :app:assembleDebug :app:testDebugUnitTest :app:dependencyInsight --dependency pdfbox-android --configuration debugRuntimeClasspath --no-daemon --console=plain
```

On Linux/macOS replace `.\gradlew.bat -p .\consumer` with
`./gradlew -p ./consumer`. The test converts Markdown to DOCX, HTML, PDF and back
to text through the public API. The debug APK is written to
`consumer/app/build/outputs/apk/debug/app-debug.apk`. Dependency insight must
show `pdfbox-android:2.0.27.0` through the library project.

The library owns its Dokka plugin and source-set configuration so consumers
do not need to replicate the toolkit root's documentation setup. Previously,
the standalone application failed during configuration because the Maven
Javadoc task referenced a Dokka task applied only by the toolkit root.
This local build does not sign or publish anything.

Consumer unit tests run on Robolectric SDK 35. Building a minimum-SDK-23 APK
does not prove execution on API 23; device/emulator execution remains X03.

## Compiled AAR consumer check (W10)

The [AAR consumer](../mobile%20development%20support/consumer-aar) is a separate
Gradle application build that does not include the library project. It consumes
`android/build/outputs/aar/android-release.aar`, resolves the declared PDFBox
Android dependency, and compiles Kotlin and Java JUnit consumers against the
artifact's public API. From `mobile development support`, build the release AAR
and then run:

```powershell
.\gradlew.bat :android:assembleRelease --no-daemon --console=plain
.\gradlew.bat -p .\consumer-aar :app:testDebugUnitTest :app:assembleDebug :app:lintDebug --no-daemon --console=plain
```

On Linux/macOS replace `.\gradlew.bat` with `./gradlew`. The tests exercise
capability discovery, options, typed errors, conversions, Kotlin defaults, and
Java's compiled full-argument signatures. CI runs the same sequence. This
verifies the release AAR's classes and runtime dependency wiring, but it does
not verify a Maven Central publication, remote POM metadata, signatures, or
registry availability. Those checks remain owned by Objective Y.
