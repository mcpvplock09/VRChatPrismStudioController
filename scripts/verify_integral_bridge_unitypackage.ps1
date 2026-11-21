param(
    [string]$ReferenceProject = "D:\Unity\Airi_CN_HD",
    [string]$UnityPath = "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe",
    [string]$PackagePath = ""
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$BuildRoot = Join-Path $Root "build"
$Project = Join-Path $BuildRoot "IntegralBridgeUnitypackageProject"
$ImportLog = Join-Path $BuildRoot "integral-bridge-unitypackage-import.log"
$VerifyLog = Join-Path $BuildRoot "integral-bridge-unitypackage-verify.log"
$ReferencePackages = Join-Path $ReferenceProject "Packages"
$TestSource = Join-Path $Root "unity\IntegralCaptureBridgeTests"
$TestTarget = Join-Path $Project "Assets\IntegralBridgeVerification"

if (-not $PackagePath) {
    $PackagePath = Join-Path $Root "dist\IntegralCaptureBridge-1.1.0.unitypackage"
}
$PackagePath = [System.IO.Path]::GetFullPath($PackagePath)
if (-not (Test-Path -LiteralPath $PackagePath -PathType Leaf)) {
    throw "Integral bridge Unity package was not found: $PackagePath"
}
if (-not (Test-Path -LiteralPath $UnityPath -PathType Leaf)) {
    throw "Unity editor was not found: $UnityPath"
}
if (-not (Test-Path -LiteralPath $ReferencePackages -PathType Container)) {
    throw "Reference Unity Packages folder was not found: $ReferencePackages"
}

New-Item -ItemType Directory -Path $Project -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Project "Assets") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Project "ProjectSettings") -Force | Out-Null
if (Test-Path -LiteralPath (Join-Path $Project "Packages")) {
    Remove-Item -LiteralPath (Join-Path $Project "Packages") -Recurse -Force
}
Copy-Item -LiteralPath $ReferencePackages -Destination (Join-Path $Project "Packages") -Recurse
$UnrelatedEmulator = Join-Path $Project "Packages\lyuma.av3emulator"
if (Test-Path -LiteralPath $UnrelatedEmulator) {
    Remove-Item -LiteralPath $UnrelatedEmulator -Recurse -Force
}
Copy-Item `
    -LiteralPath (Join-Path $ReferenceProject "ProjectSettings\ProjectVersion.txt") `
    -Destination (Join-Path $Project "ProjectSettings\ProjectVersion.txt") `
    -Force

foreach ($LogPath in @($ImportLog, $VerifyLog)) {
    if (Test-Path -LiteralPath $LogPath) {
        Remove-Item -LiteralPath $LogPath -Force
    }
}

$ImportProcess = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $Project,
        "-importPackage",
        $PackagePath,
        "-logFile",
        $ImportLog
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $ImportProcess.WaitForExit(300000)) {
    Stop-Process -Id $ImportProcess.Id -Force -ErrorAction SilentlyContinue
    throw "Unity package import timed out."
}
if ($ImportProcess.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $ImportLog) {
        Get-Content -LiteralPath $ImportLog -Tail 250
    }
    throw "Unity package import failed with exit code $($ImportProcess.ExitCode)."
}

$ImportedPrefab = Join-Path $Project `
    "Assets\PSC\IntegralCaptureBridge\Runtime\Prefabs\PSC Integral Capture Bridge.prefab"
if (-not (Test-Path -LiteralPath $ImportedPrefab -PathType Leaf)) {
    throw "Imported bridge prefab is missing: $ImportedPrefab"
}

if (Test-Path -LiteralPath $TestTarget) {
    Remove-Item -LiteralPath $TestTarget -Recurse -Force
}
Copy-Item -LiteralPath $TestSource -Destination $TestTarget -Recurse

$VerifyProcess = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $Project,
        "-executeMethod",
        "PSC.IntegralCaptureBridge.Tests.IntegralBridgeVerification.Run",
        "-logFile",
        $VerifyLog
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $VerifyProcess.WaitForExit(300000)) {
    Stop-Process -Id $VerifyProcess.Id -Force -ErrorAction SilentlyContinue
    throw "Unity package verification timed out."
}
if ($VerifyProcess.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $VerifyLog) {
        Get-Content -LiteralPath $VerifyLog -Tail 250
    }
    throw "Unity package verification failed with exit code $($VerifyProcess.ExitCode)."
}

if (-not (Select-String `
        -LiteralPath $VerifyLog `
        -Pattern "PSC_INTEGRAL_BRIDGE_VERIFICATION_OK" `
        -Quiet)) {
    Get-Content -LiteralPath $VerifyLog -Tail 250
    throw "Imported Integral bridge did not complete NDMF verification."
}

Write-Output "Integral .unitypackage import and synthetic NDMF verification passed."
Write-Output "Import log: $ImportLog"
Write-Output "Verification log: $VerifyLog"
