[CmdletBinding()]
param(
    [string]$Python = "python",
    [ValidateSet("Auto", "Gpu", "Cpu")]
    [string]$OnnxBackend = "Auto",
    [switch]$Recreate,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$VenvRoot = Join-Path $ProjectRoot ".venv-ai"
$VenvPython = if ($IsWindows -or $env:OS -eq "Windows_NT") {
    Join-Path $VenvRoot "Scripts\python.exe"
} else {
    Join-Path $VenvRoot "bin/python"
}
$ModelRoot = Join-Path $ProjectRoot "models"

function Resolve-PythonCommand {
    param([string]$Command)
    if (Test-Path -LiteralPath $Command) {
        return (Resolve-Path -LiteralPath $Command).Path
    }
    $resolved = Get-Command $Command -ErrorAction Stop
    return $resolved.Source
}

function Assert-UnderProject {
    param([string]$Target, [string]$Leaf)
    $resolvedParent = (Resolve-Path -LiteralPath (Split-Path -Parent $Target)).Path
    if (-not $resolvedParent.StartsWith($ProjectRoot + [IO.Path]::DirectorySeparatorChar)) {
        throw "Refusing to modify path outside project: $Target"
    }
    if ((Split-Path -Leaf $Target) -ne $Leaf) {
        throw "Unexpected target path: $Target"
    }
}

$BasePython = Resolve-PythonCommand $Python
Write-Host "Project: $ProjectRoot"
Write-Host "Base Python: $BasePython"
Write-Host "AI Python: $VenvPython"
Write-Host "Model root: $ModelRoot"

if (-not $CheckOnly) {
    if ($Recreate -and (Test-Path -LiteralPath $VenvRoot)) {
        Assert-UnderProject -Target $VenvRoot -Leaf ".venv-ai"
        Remove-Item -LiteralPath $VenvRoot -Recurse -Force
    }
    if (-not (Test-Path -LiteralPath $VenvPython)) {
        Write-Host "Creating .venv-ai with system site packages..."
        & $BasePython -m venv --system-site-packages $VenvRoot
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create .venv-ai"
        }
    }

    & $VenvPython -c "import torch, torchvision"
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "PyTorch was not found in the base Python environment."
        Write-Host "Installing the default PyTorch build into .venv-ai..."
        & $VenvPython -m pip install "torch>=2.2" "torchvision>=0.17"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to install PyTorch. Install the CUDA build suitable for your driver, then rerun setup."
        }
    }

    Write-Host "Installing AI runtime packages..."
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install `
        "websockets>=12,<16" `
        "SpoutGL>=0.1,<1" `
        "Pillow>=10" `
        "opencv-python>=4.8,<6" `
        "huggingface_hub>=0.28,<2" `
        "transformers>=4.49,<5" `
        "sentencepiece>=0.2" `
        "accelerate>=1.0,<2" `
        "safetensors>=0.4" `
        "numpy>=1.26,<2" `
        "insightface==0.7.3" `
        "hpsv2==1.2.0"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install core AI runtime packages"
    }
    & $VenvPython -m pip install `
        "hbutils>=0.9" `
        "hfutils>=0.9" `
        "emoji<2.12" `
        "pilmoji>=1.3" `
        "shapely" `
        "pyclipper" `
        "deprecation" `
        "bchlib" `
        "piexif" `
        "pyrfc6266" `
        "urlobject" `
        "pytimeparse" `
        "bitmath" `
        "chardet<5" `
        "tzlocal" `
        "natsort" `
        "wcmatch>=10" `
        "cachetools" `
        "random-user-agent"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install anime detector dependencies"
    }
    & $VenvPython -m pip install --no-deps "dghs-imgutils==0.19.0"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install dghs-imgutils without replacing OpenCV"
    }

    $LbpDir = Join-Path $ModelRoot "lbpcascade_animeface"
    New-Item -ItemType Directory -Path $LbpDir -Force | Out-Null
    $LbpModel = Join-Path $LbpDir "lbpcascade_animeface.xml"
    if (-not (Test-Path -LiteralPath $LbpModel)) {
        Invoke-WebRequest `
            -Uri "https://raw.githubusercontent.com/nagadomi/lbpcascade_animeface/master/lbpcascade_animeface.xml" `
            -OutFile $LbpModel
    }

    $hpsOpenClipDir = & $VenvPython -c "import hpsv2; from pathlib import Path; print((Path(hpsv2.__file__).resolve().parent / 'src' / 'open_clip').as_posix())"
    if ($LASTEXITCODE -ne 0 -or -not $hpsOpenClipDir) {
        throw "Unable to locate hpsv2 open_clip package directory"
    }
    $hpsAsset = Join-Path $hpsOpenClipDir "bpe_simple_vocab_16e6.txt.gz"
    if (-not (Test-Path -LiteralPath $hpsAsset)) {
        Write-Host "Downloading HPS v2 tokenizer asset..."
        Invoke-WebRequest `
            -Uri "https://raw.githubusercontent.com/openai/CLIP/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6/clip/bpe_simple_vocab_16e6.txt.gz" `
            -OutFile $hpsAsset
    }
    & $VenvPython -c "import gzip; gzip.open(r'$($hpsAsset.Replace("'", "''"))', 'rb').read(64)"
    if ($LASTEXITCODE -ne 0) {
        throw "HPS v2 tokenizer asset is not a valid gzip file"
    }

    $UseGpu = $false
    if ($OnnxBackend -eq "Gpu") {
        $UseGpu = $true
    } elseif ($OnnxBackend -eq "Auto") {
        $UseGpu = $null -ne (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
    }
    if ($UseGpu) {
        Write-Host "Installing ONNX Runtime GPU..."
        & $VenvPython -m pip install --upgrade --force-reinstall "onnxruntime-gpu>=1.20,<2"
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "ONNX Runtime GPU install failed; falling back to CPU."
            $UseGpu = $false
        } else {
            $providers = & $VenvPython -c "import onnxruntime; print(','.join(onnxruntime.get_available_providers()))"
            if ($LASTEXITCODE -ne 0 -or $providers -notmatch "CUDAExecutionProvider") {
                Write-Warning "CUDAExecutionProvider is unavailable; falling back to ONNX Runtime CPU."
                $UseGpu = $false
            }
        }
    }
    if (-not $UseGpu) {
        Write-Host "Installing ONNX Runtime CPU..."
        & $VenvPython -m pip install --upgrade --force-reinstall "onnxruntime>=1.20,<2"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to install ONNX Runtime CPU"
        }
    }
}

if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw ".venv-ai is missing. Run this script without -CheckOnly first."
}

$env:VRC_PSC_MODEL_ROOT = $ModelRoot
Write-Host "Verifying imports, CUDA, ONNX providers, and model files..."
& $VenvPython -c @"
import importlib, json, os, sys
from pathlib import Path
from ai_service.model_registry import ModelRegistry
registry = ModelRegistry(os.environ.get('VRC_PSC_MODEL_ROOT'))
registry.apply_to_environment()
required = ['torch', 'transformers', 'insightface', 'onnxruntime', 'hpsv2', 'sentencepiece', 'imgutils']
payload = {'python': sys.executable, 'packages': {}}
missing = []
for name in required:
    try:
        module = importlib.import_module(name)
        payload['packages'][name] = getattr(module, '__version__', 'installed')
    except Exception as exc:
        missing.append(name)
        payload['packages'][name] = f'{type(exc).__name__}: {exc}'
try:
    import torch
    payload['torch_cuda'] = bool(torch.cuda.is_available())
    payload['cuda_device'] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
except Exception as exc:
    payload['torch_cuda'] = False
    payload['cuda_error'] = str(exc)
try:
    import onnxruntime
    payload['onnx_providers'] = onnxruntime.get_available_providers()
    from ai_service.onnx_runtime import resolve_onnx_providers
    payload['onnx_session_provider'] = resolve_onnx_providers(
        os.environ.get('VRC_PSC_ONNX_PROVIDER', 'auto')
    )
except Exception as exc:
    payload['onnx_providers'] = []
    payload['onnx_error'] = str(exc)
payload['model_root'] = registry.paths.root.as_posix()
payload['models'] = {k: v.to_dict() for k, v in registry.diagnostics().items()}
payload['model_blockers'] = registry.blockers()
try:
    from PIL import Image
    from hpsv2 import img_score
    img_score.device = 'cpu'
    smoke = Image.new('RGB', (64, 64), (96, 128, 160))
    score = img_score.score(
        smoke,
        'a test image',
        cp=str(registry.paths.hpsv2_checkpoint),
        hps_version='v2.1',
    )
    if isinstance(score, (list, tuple)):
        score = score[0]
    payload['hpsv2_smoke_score'] = float(score)
except Exception as exc:
    payload['hpsv2_smoke_error'] = f'{type(exc).__name__}: {exc}'
print(json.dumps(payload, indent=2, ensure_ascii=False))
if missing:
    raise SystemExit(3)
required_missing = [
    name for name in ('siglip2', 'insightface', 'pickscore', 'hpsv2')
    if not payload['models'][name]['model_present']
]
if required_missing:
    print('Missing required model files: ' + ', '.join(required_missing), file=sys.stderr)
    raise SystemExit(4)
if payload.get('hpsv2_smoke_error'):
    raise SystemExit(5)
"@
if ($LASTEXITCODE -ne 0) {
    throw "AI runtime verification failed. Review missing packages or model files above."
}

Write-Host "AI runtime setup complete."
