<#
.SYNOPSIS
  Install the Image -> 3D Studio server on Windows.

.DESCRIPTION
  Always installs the lightweight control plane (web server + mock backend +
  export pipeline) into .venv. Optionally installs GPU model backends into
  dedicated environments under envs\ so their dependencies never conflict.

  IMPORTANT — backend support on native Windows:
    * TRELLIS.2 requires Linux (custom CUDA extensions). Use WSL2 or Docker:
      see docs\DEPLOYMENT.md. This script intentionally refuses -Trellis2.
    * Hunyuan3D / TripoSG can work natively but need NVIDIA CUDA 12.4 +
      Visual Studio Build Tools (C++ workload) to compile extensions.

.EXAMPLE
  .\scripts\install.ps1                  # core server only (mock backend)
  .\scripts\install.ps1 -Hunyuan3D21     # + Hunyuan3D-2.1 in envs\hunyuan3d21
  .\scripts\install.ps1 -TripoSG
#>
param(
    [switch]$Hunyuan3D21,
    [switch]$Hunyuan3DMV,
    [switch]$TripoSG,
    [switch]$Trellis2
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Find-Python {
    foreach ($cmd in @("py -3.11", "py -3.10", "python")) {
        try {
            $v = Invoke-Expression "$cmd --version" 2>$null
            if ($v -match "Python 3\.(1[01-9]|[1-9][0-9])") { return $cmd }
        } catch {}
    }
    throw "Python 3.10+ not found. Install it from https://www.python.org/downloads/ (check 'Add to PATH')."
}

function New-Venv($Path, $PythonCmd) {
    if (-not (Test-Path "$Path\Scripts\python.exe")) {
        Write-Host ">> Creating venv at $Path"
        Invoke-Expression "$PythonCmd -m venv `"$Path`""
    }
    return "$Path\Scripts\python.exe"
}

if ($Trellis2) {
    Write-Warning "TRELLIS.2 is Linux-only (custom CUDA ops). Use WSL2:  wsl --install"
    Write-Warning "then run scripts/install.sh --trellis2 inside WSL, or use docker/ ."
    exit 1
}

$Py = Find-Python
Write-Host "Using $Py"

# ---------------------------------------------------------------- core ----
$CorePython = New-Venv "$Root\.venv" $Py
& $CorePython -m pip install --upgrade pip
& $CorePython -m pip install -r "$Root\server\requirements.txt"
Write-Host "`n[OK] Core server installed. Start it with scripts\run.ps1`n" -ForegroundColor Green

# ------------------------------------------------------------- backends ---
New-Item -ItemType Directory -Force -Path "$Root\third_party" | Out-Null

function Install-Backend($Name, $RepoUrl, $RepoDir, [scriptblock]$Extra) {
    Write-Host "`n=== Installing backend: $Name ===" -ForegroundColor Cyan
    if (-not (Test-Path $RepoDir)) {
        git clone --depth 1 $RepoUrl $RepoDir
    }
    $EnvPython = New-Venv "$Root\envs\$Name" $Py
    & $EnvPython -m pip install --upgrade pip
    # cu128 wheels: required for Blackwell GPUs (RTX 50-series, sm_120).
    # On older GPUs cu124 also works: set $env:I23D_TORCH_INDEX before running.
    $TorchIndex = if ($env:I23D_TORCH_INDEX) { $env:I23D_TORCH_INDEX } else { "https://download.pytorch.org/whl/cu128" }
    Write-Host ">> Installing PyTorch ($TorchIndex)"
    & $EnvPython -m pip install torch torchvision --index-url $TorchIndex
    & $EnvPython -m pip install -r "$Root\server\requirements-worker.txt"
    & $Extra $EnvPython
    Write-Host "[OK] $Name installed." -ForegroundColor Green
    Write-Host "     Set 'python: $Root\envs\$Name\Scripts\python.exe' for '$Name' in server\models.yaml"
}

if ($Hunyuan3D21) {
    Install-Backend "hunyuan3d21" "https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1.git" `
        "$Root\third_party\Hunyuan3D-2.1" {
        param($EnvPython)
        & $EnvPython -m pip install -r "$Root\third_party\Hunyuan3D-2.1\requirements.txt"
        Push-Location "$Root\third_party\Hunyuan3D-2.1\hy3dpaint\custom_rasterizer"
        & $EnvPython -m pip install -e .   # needs VS Build Tools C++
        Pop-Location
        Write-Host ">> Fetching RealESRGAN upscaler weights"
        $ckpt = "$Root\third_party\Hunyuan3D-2.1\hy3dpaint\ckpt"
        New-Item -ItemType Directory -Force -Path $ckpt | Out-Null
        Invoke-WebRequest -Uri "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth" `
            -OutFile "$ckpt\RealESRGAN_x4plus.pth"
    }
}

if ($Hunyuan3DMV) {
    Install-Backend "hunyuan3d2mv" "https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git" `
        "$Root\third_party\Hunyuan3D-2" {
        param($EnvPython)
        & $EnvPython -m pip install -r "$Root\third_party\Hunyuan3D-2\requirements.txt"
    }
}

if ($TripoSG) {
    Install-Backend "triposg" "https://github.com/VAST-AI-Research/TripoSG.git" `
        "$Root\third_party\TripoSG" {
        param($EnvPython)
        & $EnvPython -m pip install -r "$Root\third_party\TripoSG\requirements.txt"
    }
}

Write-Host "`nDone. Next steps:"
Write-Host "  1. (optional) python scripts\download_weights.py --model <id>   # pre-fetch weights"
Write-Host "  2. scripts\run.ps1"
Write-Host "  3. open http://127.0.0.1:8420"
