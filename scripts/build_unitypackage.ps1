param(
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$SourceRoot = Join-Path $Root "unity\IntegralCaptureBridge"
$EditorRoot = Join-Path $SourceRoot "Editor"
if (-not $OutputPath) {
    $OutputPath = Join-Path $Root "dist\IntegralCaptureBridge-1.0.0.unitypackage"
}
$OutputPath = [System.IO.Path]::GetFullPath($OutputPath)
$OutputDirectory = Split-Path -Parent $OutputPath
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

$Tar = (Get-Command tar.exe -ErrorAction Stop).Source
$BuildRoot = Join-Path $Root "build"
New-Item -ItemType Directory -Path $BuildRoot -Force | Out-Null
$Staging = Join-Path $BuildRoot ("unitypackage-staging-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Staging -Force | Out-Null

$Entries = @(
    @{
        Guid = "8e4037a2c3d34e44ab4f5df81d042203"
        Source = Join-Path $EditorRoot "IntegralCaptureBridgePlugin.cs"
        PathName = "Assets/PSC/IntegralCaptureBridge/Editor/IntegralCaptureBridgePlugin.cs"
        Meta = @"
fileFormatVersion: 2
guid: 8e4037a2c3d34e44ab4f5df81d042203
MonoImporter:
  externalObjects: {}
  serializedVersion: 2
  defaultReferences: []
  executionOrder: 0
  icon: {instanceID: 0}
  userData:
  assetBundleName:
  assetBundleVariant:
"@
    },
    @{
        Guid = "1a04db9e6bc348d6b8a70a85e6d76359"
        Source = Join-Path $EditorRoot "IntegralCaptureBridge.Editor.asmdef"
        PathName = "Assets/PSC/IntegralCaptureBridge/Editor/IntegralCaptureBridge.Editor.asmdef"
        Meta = @"
fileFormatVersion: 2
guid: 1a04db9e6bc348d6b8a70a85e6d76359
AssemblyDefinitionImporter:
  externalObjects: {}
  userData:
  assetBundleName:
  assetBundleVariant:
"@
    }
)

$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$EntryNames = [System.Collections.Generic.List[string]]::new()
try {
    foreach ($Entry in $Entries) {
        if (-not (Test-Path -LiteralPath $Entry.Source -PathType Leaf)) {
            throw "Unity source file is missing: $($Entry.Source)"
        }
        $EntryDirectory = Join-Path $Staging $Entry.Guid
        New-Item -ItemType Directory -Path $EntryDirectory -Force | Out-Null
        Copy-Item -LiteralPath $Entry.Source -Destination (Join-Path $EntryDirectory "asset")
        [System.IO.File]::WriteAllText(
            (Join-Path $EntryDirectory "pathname"),
            $Entry.PathName,
            $Utf8NoBom
        )
        [System.IO.File]::WriteAllText(
            (Join-Path $EntryDirectory "asset.meta"),
            $Entry.Meta,
            $Utf8NoBom
        )
        $EntryNames.Add($Entry.Guid)
    }

    if (Test-Path -LiteralPath $OutputPath) {
        Remove-Item -LiteralPath $OutputPath -Force
    }
    & $Tar -czf $OutputPath -C $Staging @EntryNames
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $OutputPath)) {
        throw "Unity package creation failed."
    }
    Write-Output $OutputPath
}
finally {
    $ResolvedStaging = [System.IO.Path]::GetFullPath($Staging)
    $ResolvedBuild = [System.IO.Path]::GetFullPath($BuildRoot).TrimEnd("\")
    if (
        $ResolvedStaging.StartsWith(
            $ResolvedBuild + "\",
            [System.StringComparison]::OrdinalIgnoreCase
        ) -and
        (Test-Path -LiteralPath $ResolvedStaging)
    ) {
        Remove-Item -LiteralPath $ResolvedStaging -Recurse -Force
    }
}
