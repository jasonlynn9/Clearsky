plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.omnidevicelabs.clearsky"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.omnidevicelabs.clearsky"
        minSdk = 26
        targetSdk = 35
        // CI passes the build number so each new APK installs over the last one.
        versionCode = (System.getenv("APP_VERSION_CODE") ?: "1").toInt()
        versionName = System.getenv("APP_VERSION_NAME") ?: "0.1-dev"
    }

    signingConfigs {
        // One fixed test key for CI debug builds, so each new test build installs
        // straight over the last one. The workflow sets TEST_KEYSTORE_PATH from the
        // CLEARSKY_TEST_KEYSTORE secret; without it the build uses Gradle's own debug key.
        create("test") {
            val ks = System.getenv("TEST_KEYSTORE_PATH")?.takeIf { it.isNotEmpty() }
            if (ks != null) {
                storeFile = file(ks)
                storePassword = System.getenv("TEST_STORE_PASSWORD")?.takeIf { it.isNotEmpty() } ?: "android"
                keyAlias = System.getenv("TEST_KEY_ALIAS")?.takeIf { it.isNotEmpty() } ?: "androiddebugkey"
                keyPassword = System.getenv("TEST_KEY_PASSWORD")?.takeIf { it.isNotEmpty() } ?: "android"
            }
        }
        create("release") {
            val ks = System.getenv("SIGNING_KEYSTORE_PATH")
            if (ks != null) {
                storeFile = file(ks)
                storePassword = System.getenv("SIGNING_STORE_PASSWORD")
                keyAlias = System.getenv("SIGNING_KEY_ALIAS")
                keyPassword = System.getenv("SIGNING_KEY_PASSWORD")
            }
        }
    }
    buildFeatures { buildConfig = true }

    buildTypes {
        debug {
            if (!System.getenv("TEST_KEYSTORE_PATH").isNullOrEmpty()) signingConfig = signingConfigs.getByName("test")
        }
        release {
            isMinifyEnabled = false
            if (System.getenv("SIGNING_KEYSTORE_PATH") != null) signingConfig = signingConfigs.getByName("release")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
}
