import com.vanniktech.maven.publish.AndroidSingleVariantLibrary
import com.vanniktech.maven.publish.JavadocJar
import com.vanniktech.maven.publish.SourcesJar
import org.gradle.api.artifacts.type.ArtifactTypeDefinition
import org.gradle.testing.jacoco.plugins.JacocoTaskExtension

plugins {
    id("com.android.library")
    id("org.jetbrains.dokka") version "2.3.0"
    id("com.vanniktech.maven.publish") version "0.37.0"
    jacoco
}

android {
    namespace = "com.niktifin47.apiformatfix"
    compileSdk = 35

    defaultConfig {
        minSdk = 23
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
    }

    sourceSets.getByName("test").resources.srcDir(rootProject.file("../test-fixtures"))
    sourceSets.getByName("androidTest").assets.srcDir(rootProject.file("../test-fixtures"))

    buildTypes {
        getByName("debug") {
            enableUnitTestCoverage = true
        }
    }
}

kotlin {
    jvmToolchain(17)
}

dokka {
    moduleName.set("api-format-fix-android")
    dokkaSourceSets.configureEach {
        suppress.set(name != "main")
    }
}

androidComponents.onVariants(androidComponents.selector().withBuildType("debug")) { variant ->
    val dependencyJars = variant.compileConfiguration.incoming.artifactView {
        attributes.attribute(ArtifactTypeDefinition.ARTIFACT_TYPE_ATTRIBUTE, "android-classes-jar")
    }.files
    // Document shared sources once, with the Android and dependency classpaths.
    dokka.dokkaSourceSets.register("main") {
        sourceRoots.from(layout.projectDirectory.dir("src/main/kotlin"))
        classpath.from(androidComponents.sdkComponents.bootClasspath, dependencyJars)
    }
}

mavenPublishing {
    configure(AndroidSingleVariantLibrary(
        variant = "release",
        javadocJar = JavadocJar.Dokka("dokkaGeneratePublicationHtml"),
        sourcesJar = SourcesJar.Sources(),
    ))
    coordinates("io.github.niktifin47", "LFASADC-android", "0.1")
    publishToMavenCentral()
    signAllPublications()

    pom {
        name.set("LFASADC Android")
        description.set("Android document conversion and styling toolkit")
        url.set("https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation")
        licenses {
            license {
                name.set("BSD 3-Clause License")
                url.set("https://opensource.org/license/bsd-3-clause")
            }
        }
        developers {
            developer {
                id.set("niktifin47")
                name.set("niktifin47")
                url.set("https://github.com/niktifin47")
            }
        }
        scm {
            url.set("https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation")
            connection.set("scm:git:https://github.com/niktifin47/libaryformatAndStyleAndDocumentConversation.git")
            developerConnection.set("scm:git:ssh://git@github.com/niktifin47/libaryformatAndStyleAndDocumentConversation.git")
        }
    }
}

jacoco {
    toolVersion = "0.8.12"
}

tasks.withType<Test>().configureEach {
    extensions.configure<JacocoTaskExtension> {
        isIncludeNoLocationClasses = true
        excludes = listOf("jdk.internal.*")
    }
    testLogging {
        events("failed", "skipped")
        exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL
        showCauses = true
        showStackTraces = true
    }
}

dependencies {
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
    androidTestImplementation("androidx.test:runner:1.5.2")
    androidTestImplementation("androidx.test.ext:junit:1.1.5")
}
