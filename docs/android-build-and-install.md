# Android Build & Windows Setup Guide (`Dakini Caller`)

## 1. Current Environment Gap (Verified 2026-11-27)

Before compiling the `android/` Gradle project or deploying APKs on this Windows machine, install the following missing tools (currently only Java 8 JRE `1.8.0_471` is present):

1. **JDK 17 LTS** (Required by AGP `8.7.3` & Kotlin `2.0.21`):
   - Install **Eclipse Temurin JDK 17** (or use Android Studio's bundled JetBrains Runtime 17/21).
   - Via PowerShell (`winget`):
     ```powershell
     winget install EclipseAdoptium.Temurin.17.JDK
     ```
   - Set environment variable `JAVA_HOME` (e.g., `C:\Program Files\Eclipse Adoptium\jdk-17.x.x-hotspot`) and prepend `%JAVA_HOME%\bin` to `PATH`.

2. **Android Studio & Android SDK (API 35)**:
   - Install **Android Studio** (Ladybug or newer) from `https://developer.android.com/studio`.
   - Open SDK Manager and install:
     - **Android SDK Platform 35** (`android-35`)
     - **Android SDK Build-Tools 35.0.0**
     - **Android SDK Platform-Tools** (`adb`)
   - Set `ANDROID_HOME` to `C:\Users\<user>\AppData\Local\Android\Sdk` and add `%ANDROID_HOME%\platform-tools` to `PATH`.

---

## 2. Configure `android/local.properties` (Git-Ignored)

Create `android/local.properties` (never commit):

```properties
sdk.dir=C\:\\Users\\acer\\AppData\\Local\\Android\\Sdk
DAKINI_SUPABASE_URL=https://aknvkjahehhbdgdlzlgx.supabase.co
DAKINI_SUPABASE_PUBLISHABLE_KEY=<YOUR_SUPABASE_PUBLISHABLE_KEY>
# Use 10.0.2.2 for Android Emulator pointing to host port 8000, or your LAN IP for physical phone:
DAKINI_API_BASE_URL=http://10.0.2.2:8000/api/v1/
```

---

## 3. Bootstrap Gradle Wrapper & Run Build / Tests

1. Open `c:\Users\acer\Desktop\Dakini Caller\android` in Android Studio (it will automatically download Gradle `8.10.2` from `gradle-wrapper.properties` and sync), **or** run with a local `gradle` binary:
   ```powershell
   cd "c:\Users\acer\Desktop\Dakini Caller\android"
   gradle wrapper --gradle-version 8.10.2
   .\gradlew.bat testDebugUnitTest lintDebug assembleDebug
   ```
2. Install onto a USB-connected physical Android device:
   ```powershell
   adb devices
   .\gradlew.bat installDebug
   ```
