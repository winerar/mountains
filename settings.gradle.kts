pluginManagement {
	repositories {
		google()
		// Maven Central through Google's mirror first: Central itself rate-limits busy
		// machines (HTTP 429), the mirror does not. Then Central as a fallback.
		maven("https://maven-central.storage-download.googleapis.com/maven2")
		maven("https://repo1.maven.org/maven2")
		gradlePluginPortal()
	}
}
dependencyResolutionManagement {
	repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
	repositories {
		google()
		maven("https://maven-central.storage-download.googleapis.com/maven2")
		maven("https://repo1.maven.org/maven2")
	}
}
rootProject.name = "mountains"
include(":app")
