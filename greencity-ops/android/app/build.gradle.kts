plugins {
    id("com.android.application")
    id("dev.flutter.flutter-gradle-plugin")
}

val signingFile = providers.environmentVariable("OPS_KEYSTORE_PATH").orNull
val signingStorePassword = providers.environmentVariable("OPS_KEYSTORE_PASSWORD").orNull
val signingAlias = providers.environmentVariable("OPS_KEY_ALIAS").orNull
val signingKeyPassword = providers.environmentVariable("OPS_KEY_PASSWORD").orNull
val signingReady = listOf(signingFile, signingStorePassword, signingAlias, signingKeyPassword).all { !it.isNullOrBlank() }

android {
    namespace = "vn.greencity.ops"
    compileSdk = 36
    ndkVersion = flutter.ndkVersion
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures { resValues = true }
    defaultConfig {
        applicationId = "vn.greencity.ops"
        minSdk = 29
        targetSdk = 36
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }
    signingConfigs {
        create("release") {
            if (signingReady) {
                storeFile = file(requireNotNull(signingFile))
                storePassword = signingStorePassword
                keyAlias = signingAlias
                keyPassword = signingKeyPassword
            }
        }
    }
    buildTypes {
        getByName("release") {
            signingConfig = signingConfigs.getByName("release")
        }
    }
    flavorDimensions += "environment"
    productFlavors {
        create("dev") {
            dimension = "environment"
            applicationIdSuffix = ".dev"
            versionNameSuffix = "-dev"
            resValue("string", "app_name", "GreenCity Ops Dev")
        }
        create("staging") {
            dimension = "environment"
            applicationIdSuffix = ".staging"
            versionNameSuffix = "-staging"
            resValue("string", "app_name", "GreenCity Ops Staging")
        }
        create("prod") {
            dimension = "environment"
            resValue("string", "app_name", "GreenCity Ops")
        }
    }
}

tasks.configureEach {
    if (name.matches(Regex("pre(Dev|Staging|Prod)ReleaseBuild"))) {
        doFirst {
            check(signingReady) { "Thiếu cấu hình ký GreenCity Ops. Xem README của ứng dụng." }
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter { source = "../.." }
