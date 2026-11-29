param(
    [string]$AvdName = "Dakini_Pixel_API35",
    [switch]$ColdBoot
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ToolsRoot = "$RepoRoot\.local\android-toolchain"
$SdkRoot = "$ToolsRoot\android-sdk"
$AvdHome = "$ToolsRoot\avd"
$ApkPath = "$RepoRoot\android\app\build\outputs\apk\debug\app-debug.apk"

$env:JAVA_HOME = "$ToolsRoot\jdk17"
$env:ANDROID_HOME = $SdkRoot
$env:ANDROID_SDK_ROOT = $SdkRoot
$env:ANDROID_AVD_HOME = $AvdHome
$env:Path = "$env:JAVA_HOME\bin;$SdkRoot\cmdline-tools\latest\bin;$SdkRoot\emulator;$SdkRoot\platform-tools;$env:Path"

if (-not (Test-Path $ApkPath)) {
    Write-Error "Debug APK not found at $ApkPath. Run .\android\gradlew.bat assembleDebug first."
    exit 1
}

New-Item -ItemType Directory -Force -Path $AvdHome | Out-Null
$avdList = & "$SdkRoot\cmdline-tools\latest\bin\avdmanager.bat" list avd
if ($avdList -notmatch [regex]::Escape($AvdName)) {
    Write-Host "Creating AVD '$AvdName' (pixel_7, android-35 Google APIs x86_64)..."
    "no" | & "$SdkRoot\cmdline-tools\latest\bin\avdmanager.bat" create avd `
        --force --name $AvdName `
        --package "system-images;android-35;google_apis;x86_64" `
        --device "pixel_7"
}

$configIni = Join-Path $AvdHome "$AvdName.avd\config.ini"
if (Test-Path $configIni) {
    $cfgText = Get-Content $configIni -Raw
    if ($cfgText -notmatch "hw\.keyboard\s*=\s*yes") {
        Add-Content -Path $configIni -Value "`nhw.keyboard=yes"
    }
}

$devices = & "$SdkRoot\platform-tools\adb.exe" devices | Select-String "emulator-\d+\s+device"
if (-not $devices) {
    $emuArgs = @("-avd", $AvdName, "-gpu", "auto", "-no-snapshot-save", "-no-boot-anim")
    if ($ColdBoot) { $emuArgs += "-no-snapshot-load" }
    Write-Host "Starting Android Emulator ($AvdName)..."
    Start-Process -FilePath "$SdkRoot\emulator\emulator.exe" -ArgumentList $emuArgs -WindowStyle Normal
}

Write-Host "Waiting for emulator boot completion..."
& "$SdkRoot\platform-tools\adb.exe" wait-for-device
for ($i = 0; $i -lt 90; $i++) {
    $boot = (& "$SdkRoot\platform-tools\adb.exe" shell getprop sys.boot_completed 2>$null).Trim()
    if ($boot -eq "1") { break }
    Start-Sleep -Seconds 2
}

Write-Host "Installing Dakini Caller debug APK..."
& "$SdkRoot\platform-tools\adb.exe" install -r -d $ApkPath

# Grant runtime demo permissions gracefully where supported by Android 15
foreach ($perm in @(
    "android.permission.READ_CONTACTS",
    "android.permission.CALL_PHONE",
    "android.permission.READ_PHONE_STATE",
    "android.permission.RECORD_AUDIO",
    "android.permission.POST_NOTIFICATIONS"
)) {
    cmd /c "`"$SdkRoot\platform-tools\adb.exe`" shell pm grant com.dakini.caller $perm 2>nul" | Out-Null
}

Write-Host "Launching Dakini Caller..."
& "$SdkRoot\platform-tools\adb.exe" shell am start -n com.dakini.caller/.MainActivity

$TokensPath = "$RepoRoot\.local\preview\tokens.json"
if (Test-Path $TokensPath) {
    $tokens = Get-Content $TokensPath -Raw | ConvertFrom-Json
    Write-Host ""
    Write-Host "Android Preview Login (Development Auth Mode -> Verify Dev Token with Backend):"
    Write-Host "Preview Employee Email : $($tokens.agent_email)"
    Write-Host "Employee Bearer Token  : $($tokens.agent_bearer_token)"
}
