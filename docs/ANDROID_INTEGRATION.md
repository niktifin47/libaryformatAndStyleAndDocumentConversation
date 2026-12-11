# Android packaging and local integration

The Android library can be included as a local Gradle module. The initial Maven
Central release is configured for `io.github.niktifin47:LFASADC-android:0.1`;
the dependency becomes available only after the release is published.

## Maven Central

Once version `0.1` has been published, add `google()` and `mavenCentral()` to
the application's dependency repositories, then add:

```kotlin
dependencies {
    implementation("io.github.niktifin47:LFASADC-android:0.1")
}
```

The Android API package remains `com.niktifin47.apiformatfix`. PDFBox Android is
declared as a transitive dependency.

## Add the local module

Use a tested source revision (commit SHA or tag) as a sibling checkout or Git
submodule. The current module uses JDK 17, Gradle 9.9.3, Android Gradle Plugin
9.5.3 with built-in Kotlin, `compileSdk` 35, `minSdk` 23, and AndroidX.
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

## Local module considerations

- The [Android module](../mobile%20development%20support/android/build.gradle.kts)
  is already an `com.android.library` project and declares `pdfbox-android`
  as a Gradle dependency. A project dependency preserves variant matching and
  transitive dependency metadata without adding an artifact repository.
- [CI](../.github/workflows/ci.yml) builds the AAR and runs Android tests and lint.
  That verifies the library build; it does not make the AAR a release. A loose
  AAR would need manual dependency and version management.
- Source inclusion does not require waiting for a Maven Central release.
