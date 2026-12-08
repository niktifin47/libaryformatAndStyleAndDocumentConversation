import com.android.build.api.variant.LibraryAndroidComponentsExtension
import org.gradle.api.artifacts.type.ArtifactTypeDefinition
import org.jetbrains.dokka.gradle.DokkaExtension

plugins {
    id("com.android.library") version "9.5.3" apply false
    id("org.jetbrains.dokka") version "2.3.0" apply false
}

project(":android") {
    apply(plugin = "org.jetbrains.dokka")
    pluginManager.withPlugin("com.android.library") {
        val androidComponents = extensions.getByType<LibraryAndroidComponentsExtension>()
        val dokka = extensions.getByType<DokkaExtension>()
        dokka.moduleName.set("api-format-fix-android")
        androidComponents.onVariants(androidComponents.selector().withBuildType("debug")) { variant ->
            val dependencyJars = variant.compileConfiguration.incoming.artifactView {
                attributes.attribute(ArtifactTypeDefinition.ARTIFACT_TYPE_ATTRIBUTE, "android-classes-jar")
            }.files
            // AGP's built-in Kotlin does not register Dokka source sets automatically.
            dokka.dokkaSourceSets.register("main") {
                sourceRoots.from(layout.projectDirectory.dir("src/main/kotlin"))
                classpath.from(androidComponents.sdkComponents.bootClasspath, dependencyJars)
            }
        }
    }
}
