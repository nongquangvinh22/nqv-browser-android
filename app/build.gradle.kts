plugins {
    id("com.android.application")
}

android {
    namespace = "vn.nongquangvinh.nqvbrowser"
    compileSdk = 37

    defaultConfig {
        applicationId = "vn.nongquangvinh.nqvbrowser"
        minSdk = 29
        targetSdk = 35
        versionCode = 11
        versionName = "2.0.3"
        testInstrumentationRunner = "android.test.InstrumentationTestRunner"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
            freeCompilerArgs.add("-Xjvm-default=all")
        }
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }

    packaging {
        resources.excludes += setOf("META-INF/AL2.0")
    }
}

dependencies {
    // Brave adblock-rust 0.13.x via the MPL-2.0 Kotlin/JNI wrapper.
    implementation("io.github.mlm-games:adblock:0.1.3")
    implementation("androidx.work:work-runtime:2.12.0")
    // QWEA0 MIT Liquid Glass: classic backdrop blur on API 24+; optional AGSL touch lens on API 33+.
    implementation("com.github.QWEA0:liquidglass:v2.0.11")
    // Lightweight spring physics for Android 10-12 and controls with native drag gestures.
    implementation("androidx.dynamicanimation:dynamicanimation:1.0.0")
    // EXPLICIT PROPRIETARY EXCEPTION: Google ML Kit SDKs are not open-source dependencies.
    // See THIRD_PARTY_NOTICES.md and the in-app "Nguồn & giấy phép bên thứ ba" disclosure.
    // Keep only while accepting that the APK is not 100% FOSS; models download on demand and run on-device.
    implementation("com.google.mlkit:translate:17.0.3")
    implementation("com.google.mlkit:language-id:17.0.6")
    testImplementation("junit:junit:4.13.2")
}


dependencyLocking {
    // Persist the complete resolved graph for every Android/test/lint configuration.
    lockAllConfigurations()
}
