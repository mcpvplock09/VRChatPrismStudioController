param(
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$SourceRoot = Join-Path $Root "unity\IntegralCaptureBridge"
if (-not $OutputPath) {
    $OutputPath = Join-Path $Root "dist\IntegralCaptureBridge-1.1.0.unitypackage"
}
$OutputPath = [System.IO.Path]::GetFullPath($OutputPath)
$OutputDirectory = Split-Path -Parent $OutputPath
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

$Tar = (Get-Command tar.exe -ErrorAction Stop).Source
$BuildRoot = Join-Path $Root "build"
New-Item -ItemType Directory -Path $BuildRoot -Force | Out-Null
$Staging = Join-Path $BuildRoot ("integral-unitypackage-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Staging -Force | Out-Null

$Assets = @(
    "Runtime/PscIntegralCaptureBridge.cs"
    "Runtime/PSC.IntegralCaptureBridge.Runtime.asmdef"
    "Runtime/Prefabs/PSC Integral Capture Bridge.prefab"
    "Editor/IntegralCaptureBridgePlugin.cs"
    "Editor/IntegralCaptureBridge.Editor.asmdef"
    "README.md"
    "package.json"
)

$EntryNames = [System.Collections.Generic.List[string]]::new()
try {
    foreach ($RelativePath in $Assets) {
        $Source = Join-Path $SourceRoot $RelativePath
        $MetaPath = "$Source.meta"
        if (-not (Test-Path -LiteralPath $Source -PathType Leaf)) {
            throw "Unity source file is missing: $Source"
        }
        if (-not (Test-Path -LiteralPath $MetaPath -PathType Leaf)) {
            throw "Unity meta file is missing: $MetaPath"
        }
        $Meta = [System.IO.File]::ReadAllText($MetaPath)
        $Match = [regex]::Match($Meta, "(?m)^guid:\s*([0-9a-f]+)\s*$")
        if (-not $Match.Success) {
            throw "Unity meta file has no GUID: $MetaPath"
        }
        $Guid = $Match.Groups[1].Value
        $EntryDirectory = Join-Path $Staging $Guid
        New-Item -ItemType Directory -Path $EntryDirectory -Force | Out-Null
        Copy-Item -LiteralPath $Source -Destination (Join-Path $EntryDirectory "asset")
        [System.IO.File]::WriteAllText(
            (Join-Path $EntryDirectory "asset.meta"),
            $Meta,
            [System.Text.UTF8Encoding]::new($false)
        )
        [System.IO.File]::WriteAllText(
            (Join-Path $EntryDirectory "pathname"),
            ("Assets/PSC/IntegralCaptureBridge/" + $RelativePath.Replace("\", "/")),
            [System.Text.UTF8Encoding]::new($false)
        )
        $EntryNames.Add($Guid)
    }

    if (Test-Path -LiteralPath $OutputPath) {
        Remove-Item -LiteralPath $OutputPath -Force
    }
    & $Tar -czf $OutputPath -C $Staging @EntryNames
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $OutputPath)) {
        throw "Integral bridge Unity package creation failed."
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
