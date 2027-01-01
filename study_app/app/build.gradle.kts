import java.io.FileInputStream
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// подпись тем же ключом, что и приложение Джарвиса (app/signing); нет ключа — отладочная подпись
val keyFile = rootProject.file("../app/signing/key.properties")
val keyProps = Properties().apply { if (keyFile.exists()) load(FileInputStream(keyFile)) }
val hasKey = keyFile.exists()
val buildNum = (System.getenv("BUILD_NUM") ?: "1").toInt()

android {
    namespace = "ru.ortoart.jarvis_study"
    compileSdk = 35

    defaultConfig {
        applicationId = "ru.ortoart.jarvis_study"
        minSdk = 26
        // 33: библиотека USB-камеры написана под старые правила Android; новее — риск падений при подключении
        targetSdk = 33
        versionCode = buildNum
        versionName = "0.$buildNum"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }

    signingConfigs {
        if (hasKey) create("release") {
            keyAlias = keyProps["keyAlias"] as String
            keyPassword = keyProps["keyPassword"] as String
            storeFile = rootProject.file("../app/signing/jarvis.jks")
            storePassword = keyProps["storePassword"] as String
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (hasKey) signingConfigs.getByName("release") else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }

    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true
            pickFirsts += listOf("**/libc++_shared.so", "**/libjpeg-turbo1500.so", "**/libusb100.so", "**/libuvc.so", "**/libUVCCamera.so")
        }
    }
}

dependencies {
    // UVC-камеры по USB: форк saki4510t/UVCCamera (alexey-pelykh), Maven Central, Apache 2.0
    implementation("org.uvccamera:lib:0.0.13")
    // слово «Джарвис» без интернета — как в приложении Джарвиса на телефоне
    implementation("com.alphacephei:vosk-android:0.3.47@aar")
    implementation("net.java.dev.jna:jna:5.13.0@aar")
    // живой разговор: WebSocket до Учёбы на компьютере
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
