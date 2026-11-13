param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $Root

Write-Host "[1/5] Generating transparent branding assets"
python scripts/prepare_branding.py
if ($LASTEXITCODE -ne 0) { throw "Branding generation failed." }

Write-Host "[2/5] Running unit tests"
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed." }

Write-Host "[3/5] Running headless self-test"
python start.py --headless-self-test
if ($LASTEXITCODE -ne 0) { throw "Headless self-test failed." }

Write-Host "[4/5] Building PyInstaller onedir bundle"
python -m PyInstaller --noconfirm --clean VRChatPrismStudioController.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$DistRoot = Join-Path $Root "dist\VRChatPrismStudioController"
$ModelDir = Join-Path $DistRoot "model"
New-Item -ItemType Directory -Path $ModelDir -Force | Out-Null
$ConfigPath = Join-Path $DistRoot "config.json"
if (Test-Path -LiteralPath $ConfigPath) {
    Remove-Item -LiteralPath $ConfigPath -Force
}

$PortableZip = Join-Path $Root "dist\VRChatPrismStudioController-portable-2.0.0.zip"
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

if ($SkipInstaller) {
    Write-Host "[5/5] Installer skipped by request"
    Write-Host "Portable bundle: $DistRoot"
    Write-Host "Portable archive: $PortableZip"
    exit 0
}

$IsccCandidates = @(
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Iscc = $IsccCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $Iscc) {
    throw "Inno Setup 6 was not found. Install it or run with -SkipInstaller."
}

Write-Host "[5/5] Building per-user installer"
& $Iscc (Join-Path $Root "installer\VRChatPrismStudioController.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed." }

$Installer = Join-Path $Root "dist\installer\VRChatPrismStudioController-2.0.0-Setup.exe"
$Checksums = Join-Path $Root "dist\SHA256SUMS.txt"
$ChecksumLines = @(
    (Get-FileHash -LiteralPath $PortableZip -Algorithm SHA256).Hash + "  " + (Split-Path -Leaf $PortableZip),
    (Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash + "  " + (Split-Path -Leaf $Installer)
)
Set-Content -LiteralPath $Checksums -Value $ChecksumLines -Encoding ascii

Write-Host "Release complete."
Write-Host "Portable bundle: $DistRoot"
Write-Host "Portable archive: $PortableZip"
Write-Host "Installer: $Root\dist\installer"
Write-Host "Checksums: $Checksums"
