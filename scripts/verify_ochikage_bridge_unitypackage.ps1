param(
    [string]$ReferenceProject = "D:\Unity\Airi_CN_HD",
    [string]$UnityPath = "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$BuildRoot = Join-Path $Root "build"
$Project = Join-Path $BuildRoot "OchikageUnityPackageProject"
$Package = Join-Path $BuildRoot "OchikageOscBridge-import-test.unitypackage"
$Log = Join-Path $BuildRoot "ochikage-unitypackage-import.log"
$ReferencePackages = Join-Path $ReferenceProject "Packages"
$TestSource = Join-Path $Root "unity\OchikageOscBridgeTests"
$TestTarget = Join-Path $Project "Assets\OchikageBridgeVerification"
$ImportLog = Join-Path $BuildRoot "ochikage-unitypackage-import-only.log"

& (Join-Path $PSScriptRoot "build_ochikage_bridge_unitypackage.ps1") `
    -OutputPath $Package
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Package)) {
    throw "Ochikage bridge Unity package build failed."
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
if (Test-Path -LiteralPath $TestTarget) {
    Remove-Item -LiteralPath $TestTarget -Recurse -Force
}
Copy-Item `
    -LiteralPath (Join-Path $ReferenceProject "ProjectSettings\ProjectVersion.txt") `
    -Destination (Join-Path $Project "ProjectSettings\ProjectVersion.txt") `
    -Force
if (Test-Path -LiteralPath $Log) {
    Remove-Item -LiteralPath $Log -Force
}
if (Test-Path -LiteralPath $ImportLog) {
    Remove-Item -LiteralPath $ImportLog -Force
}

$Process = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $Project,
        "-importPackage",
        $Package,
        "-logFile",
        $ImportLog
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $Process.WaitForExit(300000)) {
    Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
    throw "Unity package import timed out."
}
if ($Process.ExitCode -ne 0) {
    Get-Content -LiteralPath $ImportLog -Tail 250
    throw "Unity package import failed with exit code $($Process.ExitCode)."
}
if (-not (Test-Path `
        -LiteralPath (Join-Path $Project "Assets\PSC\OchikageOscBridge"))) {
    throw "Unity package did not create the expected Assets/PSC path."
}

if (Test-Path -LiteralPath $TestTarget) {
    Remove-Item -LiteralPath $TestTarget -Recurse -Force
}
Copy-Item -LiteralPath $TestSource -Destination $TestTarget -Recurse

$Process = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $Project,
        "-executeMethod",
        "PSC.OchikageOscBridge.Tests.OchikageBridgeVerification.Run",
        "-logFile",
        $Log
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $Process.WaitForExit(300000)) {
    Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
    throw "Unity package import verification timed out."
}
if ($Process.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $Log) {
        Get-Content -LiteralPath $Log -Tail 250
    }
    throw "Unity package import verification failed with exit code $($Process.ExitCode)."
}
if (-not (Select-String `
        -LiteralPath $Log `
        -Pattern "PSC_OCHIKAGE_BRIDGE_VERIFICATION_OK" `
        -Quiet)) {
    Get-Content -LiteralPath $Log -Tail 250
    throw "Imported Ochikage bridge did not pass NDMF verification."
}

Write-Output "Ochikage .unitypackage import and NDMF verification passed."
