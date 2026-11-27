param(
    [ValidateSet("phone", "compact", "tablet", "reset")]
    [string]$Preset = "phone"
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Adb = "$RepoRoot\.local\android-toolchain\android-sdk\platform-tools\adb.exe"

switch ($Preset) {
    "phone"   { & $Adb shell wm size 1080x2400; & $Adb shell wm density 420 }
    "compact" { & $Adb shell wm size 720x1280;  & $Adb shell wm density 320 }
    "tablet"  { & $Adb shell wm size 1600x2560; & $Adb shell wm density 320 }
    "reset"   { & $Adb shell wm size reset;     & $Adb shell wm density reset }
}
& $Adb shell wm size
& $Adb shell wm density
