plugins {
    id("com.android.application")
}

android {
    namespace = "com.niktifin47.consumer"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.niktifin47.consumer"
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
}

kotlin {
    jvmToolchain(17)
}

val releaseMavenVersion = providers.gradleProperty("releaseMavenVersion").orNull

dependencies {
    if (releaseMavenVersion == null) {
        implementation(project(":api-format-fix"))
    } else {
        implementation("io.github.niktifin47:LFASADC-android:$releaseMavenVersion")
    }
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
}
