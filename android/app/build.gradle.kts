plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "id.kasirtoko.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "id.kasirtoko.app"
        minSdk = 29
        targetSdk = 34
        versionCode = 44
        versionName = "2.12.27"
        // HP modern = arm64-v8a. x86_64 hanya untuk emulator Android Studio.
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        pip { install("pillow") }   // dipakai nota.py untuk memperkecil foto nota
    }
}

dependencies {
    // Samakan semua versi Kotlin (mencegah "Duplicate class kotlin.*" antara stdlib 1.8.22 dan jdk7/jdk8 1.6.21)
    implementation(platform("org.jetbrains.kotlin:kotlin-bom:1.8.22"))
    implementation("androidx.activity:activity:1.9.3")
}
