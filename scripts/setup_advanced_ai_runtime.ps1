[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$Recreate,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$HpsVenv = Join-Path $ProjectRoot ".venv-hpsv3"
$AnimeVenv = Join-Path $ProjectRoot ".venv-anime"
$RuntimeRepo = Join-Path $ProjectRoot ".runtime\hpsv3-4bit"
$PythonInstallDir = Join-Path $ProjectRoot ".runtime\python"
$HpsRevision = "a4c8dc5e787dff0b2983d85c50e55ffce6fe536f"

function Resolve-PythonCommand([string]$Command) {
    if (Test-Path -LiteralPath $Command) {
        return (Resolve-Path -LiteralPath $Command).Path
    }
    return (Get-Command $Command -ErrorAction Stop).Source
}

$BasePython = Resolve-PythonCommand $Python
$HpsPython = Join-Path $HpsVenv "Scripts\python.exe"
$AnimePython = Join-Path $AnimeVenv "Scripts\python.exe"

if (-not $CheckOnly) {
    & $BasePython -m pip install --upgrade uv
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install uv"
    }
    $Uv = (Get-Command uv -ErrorAction Stop).Source
    New-Item -ItemType Directory -Path $PythonInstallDir -Force | Out-Null
    $env:UV_PYTHON_INSTALL_DIR = $PythonInstallDir
    & $Uv python install 3.12 --install-dir $PythonInstallDir
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install Python 3.12 through uv"
    }
    if ($Recreate) {
        foreach ($target in @($HpsVenv, $AnimeVenv, $RuntimeRepo)) {
            if (Test-Path -LiteralPath $target) {
                $resolved = (Resolve-Path -LiteralPath $target).Path
                if (-not $resolved.StartsWith($ProjectRoot + [IO.Path]::DirectorySeparatorChar)) {
                    throw "Refusing to remove outside project: $resolved"
                }
                Remove-Item -LiteralPath $resolved -Recurse -Force
            }
        }
    }
    if (-not (Test-Path -LiteralPath $RuntimeRepo)) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $RuntimeRepo) -Force | Out-Null
        git clone https://github.com/Stella2211/hpsv3-4bit.git $RuntimeRepo
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to clone hpsv3-4bit"
        }
    }
    git -C $RuntimeRepo fetch --all
    git -C $RuntimeRepo checkout $HpsRevision
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to checkout pinned hpsv3-4bit revision"
    }
    $oldProjectEnvironment = $env:UV_PROJECT_ENVIRONMENT
    try {
        $env:UV_PROJECT_ENVIRONMENT = $HpsVenv
        & $Uv sync --project $RuntimeRepo
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to sync hpsv3-4bit runtime"
        }
    } finally {
        $env:UV_PROJECT_ENVIRONMENT = $oldProjectEnvironment
    }
    if (-not (Test-Path -LiteralPath $AnimePython)) {
        & $Uv venv --python 3.12 $AnimeVenv
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create .venv-anime"
        }
    }
    & $Uv pip install --python $AnimePython `
        --index-url https://download.pytorch.org/whl/cu130 `
        --reinstall "torch==2.14.0+cu130" "torchvision==0.29.0+cu130"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install CUDA PyTorch for anime detector"
    }
    & $Uv pip install --python $AnimePython "anime-face-detector>=0.1.0"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install anime-face-detector"
    }
}

if (-not (Test-Path -LiteralPath $HpsPython)) {
    throw ".venv-hpsv3 is missing; run without -CheckOnly first"
}
if (-not (Test-Path -LiteralPath $AnimePython)) {
    throw ".venv-anime is missing; run without -CheckOnly first"
}

Write-Host "Verifying advanced AI runtimes..."
if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot "models\hpsv3-nf4"))) {
    throw "models/hpsv3-nf4 is missing; run scripts/download_models.py --only hpsv3-nf4"
}
& $HpsPython -c "import hpsv3_4bit, torch; print('hpsv3_4bit ok, cuda=', torch.cuda.is_available())"
if ($LASTEXITCODE -ne 0) {
    throw "HPSv3 runtime verification failed"
}
& $AnimePython -c "import torch; from anime_face_detector import create_detector; print('anime-face-detector ok, cuda=', torch.cuda.is_available())"
if ($LASTEXITCODE -ne 0) {
    throw "Anime face detector runtime verification failed"
}
Write-Host "Advanced AI runtime setup complete."
