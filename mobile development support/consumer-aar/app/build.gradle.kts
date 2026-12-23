plugins {
    id("com.android.application")
}

android {
    namespace = "com.niktifin47.consumer.aar"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.niktifin47.consumer.aar"
        minSdk = 23
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
    }

    sourceSets.getByName("test").kotlin.directories.add(
        "../../android/src/test/kotlin/com/niktifin47/examples",
    )
}

kotlin {
    jvmToolchain(17)
}

dependencies {
    implementation(files(rootProject.file("../android/build/outputs/aar/android-release.aar")))
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
}
