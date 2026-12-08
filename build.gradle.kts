buildscript {
    repositories {
        google()
        mavenCentral()
    }
    dependencies {
        // Pin the built-in Kotlin compiler to the same release used by adblock-rs.
        classpath("org.jetbrains.kotlin:kotlin-gradle-plugin:2.4.10")
    }
}

plugins {
    id("com.android.application") version "9.3.1" apply false
}
