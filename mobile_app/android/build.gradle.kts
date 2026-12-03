buildscript {
    repositories {
        google()
        mavenCentral()
    }
    dependencies {
        classpath("com.google.gms:google-services:4.3.15")
    }
}

allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)

    afterEvaluate {
        val proj = this
        if (proj.extensions.findByName("android") != null) {
            val androidExtension = proj.extensions.getByName("android") as com.android.build.gradle.BaseExtension
            
            // Force third-party plugins (e.g. phone_state) to compile against Android API 34
            androidExtension.compileSdkVersion(36)

            if (androidExtension.namespace == null) {
                when (proj.name) {
                    "phone_state" -> androidExtension.namespace = "it.mainella.phone_state"
                    "flutter_foreground_task" -> androidExtension.namespace = "com.pravera.flutter_foreground_task"
                    else -> androidExtension.namespace = "com.kyawal." + proj.name.replace("-", "_")
                }
            }
        }
    }
}

// Separate on purpose: every project must have its settings above before any
// project is evaluated (some plugin names sort before "app").
subprojects {
    if (project.name != "app") {
        project.evaluationDependsOn(":app")
    }
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}

plugins {
    id("com.android.application") version "9.0.1" apply false
    id("org.jetbrains.kotlin.android") version "2.1.0" apply false
    id("com.google.gms.google-services") version "4.4.1"  apply false
}