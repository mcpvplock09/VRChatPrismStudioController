param(
    [string]$Root = ""
)

$ErrorActionPreference = "Stop"
if (-not $Root) {
    $Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
}
$Candidates = @(
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Iscc = $Candidates |
    Where-Object { $_ -and (Test-Path -LiteralPath $_) } |
    Select-Object -First 1
if (-not $Iscc) {
    throw "Inno Setup 6 was not found."
}

$IssueScript = Join-Path $Root "installer\VRChatPrismStudioController.iss"
$Process = Start-Process `
    -FilePath $Iscc `
    -ArgumentList @($IssueScript) `
    -PassThru `
    -Wait `
    -WindowStyle Hidden
if ($Process.ExitCode -ne 0) {
    throw "Inno Setup build failed with exit code $($Process.ExitCode)."
}
