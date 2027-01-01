import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
	alias(libs.plugins.android.application)
	alias(libs.plugins.kotlin.android)
}

// Release signing comes from the environment (CI secrets, or scripts/build.sh with a
// local keystore). Without it the release build is signed with the debug key.
val keystore: String? = System.getenv("KEYSTORE_FILE")

android {
	namespace = "io.github.winerar.mountains"
	compileSdk = 36

	defaultConfig {
		applicationId = "io.github.winerar.mountains"
		minSdk = 33
		targetSdk = 36
		versionCode = (System.getenv("VERSION_CODE") ?: "1").toInt()
		versionName = System.getenv("VERSION_NAME") ?: "0.1.0"
	}

	signingConfigs {
		create("release") {
			if (keystore != null) {
				storeFile = file(keystore)
				storePassword = System.getenv("KEYSTORE_PASSWORD")
				keyAlias = System.getenv("KEY_ALIAS")?.ifBlank { null } ?: "mountains"
				keyPassword = System.getenv("KEY_PASSWORD")?.ifBlank { null } ?: storePassword
			}
		}
	}

	buildTypes {
		release {
			isMinifyEnabled = true
			isShrinkResources = true
			proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
			signingConfig = signingConfigs.getByName(if (keystore != null) "release" else "debug")
		}
	}

	compileOptions {
		sourceCompatibility = JavaVersion.VERSION_17
		targetCompatibility = JavaVersion.VERSION_17
	}
	buildFeatures {
		buildConfig = true
	}
	lint {
		// The newer core and SDK 37 need AGP 9; see libs.versions.toml.
		disable += listOf("GradleDependency", "AndroidGradlePluginVersion", "OldTargetApi")
		warningsAsErrors = true
		abortOnError = true
	}
	packaging {
		// Kotlin's metadata for reflection, which nothing here uses
		resources.excludes += listOf("kotlin/**", "META-INF/*.version", "DebugProbesKt.bin")
	}
	androidResources {
		localeFilters += listOf("en", "es", "ru")
		// the frames are JPEG and PNG already: storing them again compressed gains nothing
		noCompress += listOf("jpg", "png", "webp")
	}
}

kotlin {
	compilerOptions {
		jvmTarget.set(JvmTarget.JVM_17)
		allWarningsAsErrors.set(true)
	}
}

dependencies {
	implementation(libs.core.ktx)

	testImplementation(libs.junit)
}
