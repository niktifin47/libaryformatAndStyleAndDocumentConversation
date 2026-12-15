pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

val releaseMavenVersion = providers.gradleProperty("releaseMavenVersion").orNull
val localMavenRepository = providers.gradleProperty("localMavenRepository").orNull
check((releaseMavenVersion == null) == (localMavenRepository == null)) {
    "releaseMavenVersion and localMavenRepository must be provided together"
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        if (localMavenRepository != null) {
            maven { url = uri(localMavenRepository) }
        }
        mavenCentral()
    }
}

rootProject.name = "api-format-fix-consumer"
include(":app")
if (releaseMavenVersion == null) {
    include(":api-format-fix")
    project(":api-format-fix").projectDir = file("../android")
}
