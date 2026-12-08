# Android packaging and local integration

**Decision:** Include `mobile development support/android` as a local Gradle
library module from a pinned source checkout. There is no supported Maven
coordinate or published Android artifact in this repository.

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

## Why source inclusion

- The [Android module](../mobile%20development%20support/android/build.gradle.kts)
  is already an `com.android.library` project and declares `pdfbox-android`
  as a Gradle dependency. A project dependency preserves variant matching and
  transitive dependency metadata without adding an artifact repository.
- [CI](../.github/workflows/ci.yml) builds the AAR and runs Android tests and lint.
  That verifies the library build; it does not make the AAR a release. A loose
  AAR would need manual dependency and version management.
- The [release workflow](../.github/workflows/release.yml) does not publish
  Android. Maven publication would require agreed coordinates and versions,
  dependency metadata, release ownership and signing, and a verified consumer
  build. Revisit it if consumers need distribution independent of repository
  access and pinning; no publication or credentials are needed for this setup.
