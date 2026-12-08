plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "vn.nongquangvinh.nqvbrowser"
    compileSdk = 35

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

    kotlinOptions {
        jvmTarget = "17"
        freeCompilerArgs += listOf("-Xjvm-default=all")
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }

    packaging {
        resources.excludes += setOf("META-INF/AL2.0")
    }
}

dependencies {
    implementation("com.github.Edsuns.AdblockAndroid:ad-filter:v0.9.1") {
        // Anko 0.10.4 is declared by the old library build but no ad-filter
        // source file imports it; excluding these unused demo UI helpers avoids
        // relying on the retired JCenter repository.
        exclude(group = "org.jetbrains.anko")
    }
    implementation("androidx.work:work-runtime:2.12.0")
    testImplementation("junit:junit:4.13.2")
}
