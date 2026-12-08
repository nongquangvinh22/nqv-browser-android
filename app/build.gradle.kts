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
        versionCode = 5
        versionName = "1.3.0"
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
        debug {
            versionNameSuffix = "-debug"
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

    // Exclude the wrapper's optional GPL-3.0 uBlock scriptlet resource asset.
    androidResources {
        ignoreAssetsPattern += ":adblock/resources.json"
    }

    packaging {
        resources.excludes += setOf("META-INF/AL2.0")
    }
}

dependencies {
    // Brave adblock-rust 0.13.x via the MPL-2.0 Kotlin/JNI wrapper.
    implementation("io.github.mlm-games:adblock:0.1.3")
    implementation("androidx.work:work-runtime:2.12.0")
    testImplementation("junit:junit:4.13.2")
}
