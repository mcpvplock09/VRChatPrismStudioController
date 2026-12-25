param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $Root

$ReleaseExcludedPlugins = @(
    & python -c "from core.release_policy import RELEASE_EXCLUDED_PLUGIN_IDS; print('\n'.join(sorted(RELEASE_EXCLUDED_PLUGIN_IDS)))"
)
if ($LASTEXITCODE -ne 0) {
    throw "Could not load the release plugin exclusion policy."
}

Write-Host "[1/7] Generating transparent branding assets"
python scripts/prepare_branding.py
if ($LASTEXITCODE -ne 0) { throw "Branding generation failed." }

Write-Host "[2/7] Running lint (ruff, skipped when unavailable)"
python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('ruff') else 1)"
if ($LASTEXITCODE -eq 0) {
    python -m ruff check .
    if ($LASTEXITCODE -ne 0) { throw "Lint failed." }
} else {
    Write-Host "  ruff is not installed; skipping lint."
}

Write-Host "[3/7] Running unit tests"
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[4/7] Running headless self-test"
python start.py --headless-self-test
if ($LASTEXITCODE -ne 0) { throw "Headless self-test failed." }

Write-Host "[4/7] Running source release smoke (languages x plugins)"
$SourceSmokeReport = Join-Path $Root "build\smoke-source.json"
python start.py --release-smoke-test --smoke-report $SourceSmokeReport
if ($LASTEXITCODE -ne 0) {
    if (Test-Path -LiteralPath $SourceSmokeReport) {
        Get-Content -LiteralPath $SourceSmokeReport
    }
    throw "Source release smoke failed."
}

Write-Host "[5/7] Building PyInstaller onedir bundle"
python -m PyInstaller --noconfirm --clean VRChatPrismStudioController.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$DistRoot = Join-Path $Root "dist\VRChatPrismStudioController"
$ConfigPath = Join-Path $DistRoot "config.json"
if (Test-Path -LiteralPath $ConfigPath) {
    Remove-Item -LiteralPath $ConfigPath -Force
}
$PluginDataDir = Join-Path $DistRoot "plugin-data"
if (Test-Path -LiteralPath $PluginDataDir) {
    Remove-Item -LiteralPath $PluginDataDir -Recurse -Force
}
foreach ($ExcludedPlugin in $ReleaseExcludedPlugins) {
    $ExcludedPluginDir = Join-Path $DistRoot "_internal\plugins\$ExcludedPlugin"
    if (Test-Path -LiteralPath $ExcludedPluginDir) {
        throw "Excluded plugin was bundled into the public release: $ExcludedPlugin"
    }
}

Write-Host "[5/7] Verifying packaged plugin locales"
$PluginDirs = Get-ChildItem -LiteralPath (Join-Path $Root "plugins") -Directory |
    Where-Object {
        $_.Name -notlike "_*" -and
        $_.Name -notin $ReleaseExcludedPlugins
    }
if ($PluginDirs.Name -notcontains "toneloom") {
    throw "Public release plugin directory is missing: toneloom"
}
foreach ($PluginDir in $PluginDirs) {
    $LocaleDir = Join-Path $PluginDir.FullName "locales"
    if (-not (Test-Path -LiteralPath $LocaleDir)) { continue }
    foreach ($LocaleFile in (Get-ChildItem -LiteralPath $LocaleDir -Filter *.json)) {
        $Packaged = Join-Path $DistRoot "_internal\plugins\$($PluginDir.Name)\locales\$($LocaleFile.Name)"
        if (-not (Test-Path -LiteralPath $Packaged)) {
            throw "Packaged locale missing: $Packaged"
        }
    }
}

Write-Host "[5/7] Running packaged EXE release smoke"
$DistSmokeReport = Join-Path $env:TEMP "vrcpsc-smoke-dist.json"
if (Test-Path -LiteralPath $DistSmokeReport) {
    Remove-Item -LiteralPath $DistSmokeReport -Force
}
$SmokeProcess = Start-Process `
    -FilePath (Join-Path $DistRoot "VRChatPrismStudioController.exe") `
    -ArgumentList "--release-smoke-test","--smoke-report",$DistSmokeReport `
    -PassThru -Wait -WindowStyle Hidden
if ($SmokeProcess.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $DistSmokeReport) {
        Get-Content -LiteralPath $DistSmokeReport
    }
    throw "Packaged EXE release smoke failed."
}
if (-not (Test-Path -LiteralPath $DistSmokeReport)) {
    throw "Packaged EXE release smoke did not produce its report."
}
$PackagedSmoke = Get-Content -LiteralPath $DistSmokeReport -Raw |
    ConvertFrom-Json
if (-not $PackagedSmoke.ok) {
    throw "Packaged EXE release smoke reported errors."
}
foreach ($ExcludedPlugin in $ReleaseExcludedPlugins) {
    if ($PackagedSmoke.plugins -contains $ExcludedPlugin) {
        throw "Packaged release unexpectedly loaded excluded plugin: $ExcludedPlugin"
    }
}
foreach ($PluginDir in $PluginDirs) {
    if ($PackagedSmoke.plugins -notcontains $PluginDir.Name) {
        throw "Packaged release smoke did not load public plugin: $($PluginDir.Name)"
    }
}

if (Test-Path -LiteralPath $ConfigPath) {
    Remove-Item -LiteralPath $ConfigPath -Force
}
if (Test-Path -LiteralPath $PluginDataDir) {
    Remove-Item -LiteralPath $PluginDataDir -Recurse -Force
}
$RuntimeLog = Join-Path $DistRoot "vrcpsc.log"
if (Test-Path -LiteralPath $RuntimeLog) {
    Remove-Item -LiteralPath $RuntimeLog -Force
}

$PortableZip = Join-Path $Root "dist\VRChatPrismStudioController-portable-2.9.0.zip"
if (Test-Path -LiteralPath $PortableZip) {
    Remove-Item -LiteralPath $PortableZip -Force
}
$ArchiveComplete = $false
for ($Attempt = 1; $Attempt -le 5; $Attempt++) {
    try {
        Start-Sleep -Milliseconds 750
        Compress-Archive -LiteralPath $DistRoot -DestinationPath $PortableZip -CompressionLevel Optimal -ErrorAction Stop
        $ArchiveComplete = $true
        break
    } catch {
        if ($Attempt -eq 5) { throw }
        if (Test-Path -LiteralPath $PortableZip) {
            Remove-Item -LiteralPath $PortableZip -Force
        }
    }
}
if (-not $ArchiveComplete) { throw "Portable archive was not created." }

Write-Host "[5/7] Verifying plugin locales inside the portable ZIP"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Zip = [System.IO.Compression.ZipFile]::OpenRead($PortableZip)
try {
    $BadRuntimeEntries = @(
        $Zip.Entries | Where-Object {
            $EntryName = $_.FullName.Replace('\', '/')
            $EntryName -match '(^|/)plugin-data(/|$)' -or
            $EntryName -match '(^|/)config\.json$' -or
            $EntryName -match '(^|/)vrcpsc\.log$'
        }
    )
    if ($BadRuntimeEntries.Count -gt 0) {
        $BadNames = ($BadRuntimeEntries | ForEach-Object { $_.FullName }) -join ', '
        throw "Portable ZIP contains runtime user data: $BadNames"
    }
    foreach ($ExcludedPlugin in $ReleaseExcludedPlugins) {
        $ExcludedEntries = @(
            $Zip.Entries | Where-Object {
                $_.FullName.Replace('\', '/') -match "(^|/)plugins/$([regex]::Escape($ExcludedPlugin))(/|$)"
            }
        )
        if ($ExcludedEntries.Count -gt 0) {
            throw "Portable ZIP contains excluded plugin: $ExcludedPlugin"
        }
    }
    foreach ($PluginDir in $PluginDirs) {
        $LocaleDir = Join-Path $PluginDir.FullName "locales"
        if (-not (Test-Path -LiteralPath $LocaleDir)) { continue }
        foreach ($LocaleFile in (Get-ChildItem -LiteralPath $LocaleDir -Filter *.json)) {
            $Relative = "_internal\plugins\$($PluginDir.Name)\locales\$($LocaleFile.Name)"
            $Entry = "VRChatPrismStudioController\" + $Relative
            if (-not ($Zip.GetEntry($Entry) -or $Zip.GetEntry(($Entry -replace '\\', '/')))) {
                throw "Portable ZIP is missing locale entry: $Entry"
            }
        }
    }
} finally {
    $Zip.Dispose()
}

Write-Host "[6/7] Packaging Unity bridge packages"
$BridgeZip = Join-Path $Root "dist\IntegralCaptureBridge-1.1.0.zip"
if (Test-Path -LiteralPath $BridgeZip) {
    Remove-Item -LiteralPath $BridgeZip -Force
}
$BridgeSource = Join-Path $Root "unity\IntegralCaptureBridge\*"
Compress-Archive -Path $BridgeSource -DestinationPath $BridgeZip -CompressionLevel Optimal
$BridgePackage = Join-Path $Root "dist\IntegralCaptureBridge-1.1.0.unitypackage"
& (Join-Path $Root "scripts\build_unitypackage.ps1") -OutputPath $BridgePackage
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $BridgePackage)) {
    throw "Unity package build failed."
}
$OchikageBridgeZip = Join-Path $Root "dist\OchikageOscBridge-1.0.0.zip"
if (Test-Path -LiteralPath $OchikageBridgeZip) {
    Remove-Item -LiteralPath $OchikageBridgeZip -Force
}
$OchikageBridgeSource = Join-Path $Root "unity\OchikageOscBridge\*"
Compress-Archive -Path $OchikageBridgeSource -DestinationPath $OchikageBridgeZip -CompressionLevel Optimal
$OchikageBridgePackage = Join-Path $Root "dist\OchikageOscBridge-1.0.0.unitypackage"
& (Join-Path $Root "scripts\build_ochikage_bridge_unitypackage.ps1") -OutputPath $OchikageBridgePackage
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $OchikageBridgePackage)) {
    throw "Ochikage bridge Unity package build failed."
}

if ($SkipInstaller) {
    Write-Host "[7/7] Installer skipped by request"
    Write-Host "Portable bundle: $DistRoot"
    Write-Host "Portable archive: $PortableZip"
    Write-Host "Unity bridge: $BridgeZip"
    Write-Host "Unity package: $BridgePackage"
    Write-Host "Ochikage bridge: $OchikageBridgeZip"
    Write-Host "Ochikage Unity package: $OchikageBridgePackage"
    exit 0
}

Write-Host "[7/7] Building per-user installer"
& (Join-Path $PSScriptRoot "build_installer.ps1") -Root $Root
if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed." }

$Installer = Join-Path $Root "dist\installer\VRChatPrismStudioController-2.9.0-Setup.exe"
$Checksums = Join-Path $Root "dist\SHA256SUMS.txt"
$Artifacts = @(
    $PortableZip
    $BridgeZip
    $BridgePackage
    $OchikageBridgeZip
    $OchikageBridgePackage
    $Installer
)
$ChecksumLines = $Artifacts | ForEach-Object {
    (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash +
        "  " +
        (Split-Path -Leaf $_)
}
[IO.File]::WriteAllLines(
    $Checksums,
    [string[]]$ChecksumLines,
    [Text.Encoding]::ASCII
)

Write-Host "Release complete."
Write-Host "Portable bundle: $DistRoot"
Write-Host "Portable archive: $PortableZip"
Write-Host "Unity bridge: $BridgeZip"
Write-Host "Unity package: $BridgePackage"
Write-Host "Ochikage bridge: $OchikageBridgeZip"
Write-Host "Ochikage Unity package: $OchikageBridgePackage"
Write-Host "Installer: $Root\dist\installer"
Write-Host "Checksums: $Checksums"
