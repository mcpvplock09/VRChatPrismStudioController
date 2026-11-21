param(
    [string]$ReferenceProject = "D:\Unity\Airi_CN_HD",
    [string]$UnityPath = "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$BuildRoot = Join-Path $Root "build"
$Project = Join-Path $BuildRoot "IntegralBridgeCompileProject"
$Log = Join-Path $BuildRoot "integral-bridge-unity-compile.log"
$ReferencePackages = Join-Path $ReferenceProject "Packages"
$PackageSource = Join-Path $Root "unity\IntegralCaptureBridge"
$PackageTarget = Join-Path $Project "Packages\dev.mcpvplock09.psc.integral-capture-bridge"
$TestSource = Join-Path $Root "unity\IntegralCaptureBridgeTests"
$TestTarget = Join-Path $Project "Assets\IntegralBridgeVerification"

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
Copy-Item -LiteralPath $PackageSource -Destination $PackageTarget -Recurse
if (Test-Path -LiteralPath $TestTarget) {
    Remove-Item -LiteralPath $TestTarget -Recurse -Force
}
Copy-Item -LiteralPath $TestSource -Destination $TestTarget -Recurse
$UnrelatedEmulator = Join-Path $Project "Packages\lyuma.av3emulator"
if (Test-Path -LiteralPath $UnrelatedEmulator) {
    Remove-Item -LiteralPath $UnrelatedEmulator -Recurse -Force
}
Copy-Item `
    -LiteralPath (Join-Path $ReferenceProject "ProjectSettings\ProjectVersion.txt") `
    -Destination (Join-Path $Project "ProjectSettings\ProjectVersion.txt") `
    -Force
if (Test-Path -LiteralPath $Log) {
    Remove-Item -LiteralPath $Log -Force
}

$Process = Start-Process `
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
        $Log
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $Process.WaitForExit(300000)) {
    Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
    throw "Unity compile timed out."
}
if ($Process.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $Log) {
        Get-Content -LiteralPath $Log -Tail 250
    }
    throw "Unity compile failed with exit code $($Process.ExitCode)."
}

if (-not (Test-Path -LiteralPath $Log)) {
    throw "Unity compile log was not created."
}
$Errors = Select-String `
    -LiteralPath $Log `
    -Pattern "integral-capture-bridge.*error CS|PSC\.IntegralCaptureBridge.*error CS" `
    -CaseSensitive:$false
if ($Errors) {
    $Errors | ForEach-Object { $_.Line }
    throw "Unity reported C# compilation errors."
}
if (-not (Select-String `
        -LiteralPath $Log `
        -Pattern "PSC_INTEGRAL_BRIDGE_VERIFICATION_OK" `
        -Quiet)) {
    Get-Content -LiteralPath $Log -Tail 250
    throw "Integral bridge NDMF verification did not complete."
}

Write-Output "Integral bridge compiled and synthetic NDMF verification passed."
Write-Output "Log: $Log"
