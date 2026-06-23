#!/usr/bin/env bash
# Install the Image -> 3D Studio server on Linux (or WSL2).
#
# Usage:
#   ./scripts/install.sh                     core server only (mock backend)
#   ./scripts/install.sh --trellis2          + TRELLIS.2 (primary, ~24GB VRAM)
#   ./scripts/install.sh --hunyuan3d21       + Hunyuan3D-2.1
#   ./scripts/install.sh --hunyuan3d2mv      + Hunyuan3D-2mv (multi-view)
#   ./scripts/install.sh --triposg           + TripoSG (low VRAM)
#   ./scripts/install.sh --all               everything
#
# Requirements for GPU backends: NVIDIA driver, CUDA toolkit 12.4 recommended,
# build-essential, git. TRELLIS.2 additionally compiles several CUDA
# extensions (flash-attn, nvdiffrast, o-voxel...) — first install is slow.

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WITH_TRELLIS2=0; WITH_HY21=0; WITH_HYMV=0; WITH_TRIPOSG=0
for arg in "$@"; do
  case "$arg" in
    --trellis2)     WITH_TRELLIS2=1 ;;
    --hunyuan3d21)  WITH_HY21=1 ;;
    --hunyuan3d2mv) WITH_HYMV=1 ;;
    --triposg)      WITH_TRIPOSG=1 ;;
    --all)          WITH_TRELLIS2=1; WITH_HY21=1; WITH_HYMV=1; WITH_TRIPOSG=1 ;;
    *) echo "Unknown option: $arg"; exit 1 ;;
  esac
done

PY=$(command -v python3.11 || command -v python3.10 || command -v python3)
echo ">> Using $PY ($($PY --version))"

# ------------------------------------------------------------------ core --
$PY -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r server/requirements.txt
echo "[OK] Core server installed."

mkdir -p third_party envs

make_env () { # name -> prints python path
  local name="$1"
  if [ ! -x "envs/$name/bin/python" ]; then $PY -m venv "envs/$name"; fi
  "envs/$name/bin/pip" install --upgrade pip >/dev/null
  echo "envs/$name/bin/python"
}

install_torch () { # env_python
  # cu128 wheels: required for Blackwell GPUs (RTX 50-series, sm_120).
  # Override for older cards: I23D_TORCH_INDEX=https://download.pytorch.org/whl/cu124
  local index="${I23D_TORCH_INDEX:-https://download.pytorch.org/whl/cu128}"
  "$1" -m pip install torch torchvision --index-url "$index"
  "$1" -m pip install -r server/requirements-worker.txt
}

# -------------------------------------------------------------- TRELLIS.2 --
if [ "$WITH_TRELLIS2" = 1 ]; then
  echo "=== Installing TRELLIS.2 ==="
  [ -d third_party/TRELLIS.2 ] || \
    git clone -b main --recursive https://github.com/microsoft/TRELLIS.2.git third_party/TRELLIS.2
  EP=$(make_env trellis2)
  install_torch "$EP"
  # Upstream setup.sh targets conda; replicate its pip steps inside our venv.
  (
    cd third_party/TRELLIS.2
    # shellcheck disable=SC1091
    source "$ROOT/envs/trellis2/bin/activate"
    ./setup.sh --basic --flash-attn --nvdiffrast --nvdiffrec --cumesh --o-voxel --flexgemm
  )
  echo "[OK] TRELLIS.2 installed."
  echo "     Set 'python: $ROOT/envs/trellis2/bin/python' for 'trellis2' in server/models.yaml"
fi

# ----------------------------------------------------------- Hunyuan3D-2.1 --
if [ "$WITH_HY21" = 1 ]; then
  echo "=== Installing Hunyuan3D-2.1 ==="
  [ -d third_party/Hunyuan3D-2.1 ] || \
    git clone --depth 1 https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1.git third_party/Hunyuan3D-2.1
  EP=$(make_env hunyuan3d21)
  install_torch "$EP"
  "$EP" -m pip install -r third_party/Hunyuan3D-2.1/requirements.txt
  (cd third_party/Hunyuan3D-2.1/hy3dpaint/custom_rasterizer && "$ROOT/$EP" -m pip install -e .)
  (cd third_party/Hunyuan3D-2.1/hy3dpaint/DifferentiableRenderer && bash compile_mesh_painter.sh)
  mkdir -p third_party/Hunyuan3D-2.1/hy3dpaint/ckpt
  wget -nc https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth \
      -P third_party/Hunyuan3D-2.1/hy3dpaint/ckpt
  echo "[OK] Hunyuan3D-2.1 installed -> python: $ROOT/envs/hunyuan3d21/bin/python"
fi

# ----------------------------------------------------------- Hunyuan3D-2mv --
if [ "$WITH_HYMV" = 1 ]; then
  echo "=== Installing Hunyuan3D-2 (multi-view) ==="
  [ -d third_party/Hunyuan3D-2 ] || \
    git clone --depth 1 https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git third_party/Hunyuan3D-2
  EP=$(make_env hunyuan3d2mv)
  install_torch "$EP"
  "$EP" -m pip install -r third_party/Hunyuan3D-2/requirements.txt
  echo "[OK] Hunyuan3D-2mv installed -> python: $ROOT/envs/hunyuan3d2mv/bin/python"
fi

# ---------------------------------------------------------------- TripoSG --
if [ "$WITH_TRIPOSG" = 1 ]; then
  echo "=== Installing TripoSG ==="
  [ -d third_party/TripoSG ] || \
    git clone --depth 1 https://github.com/VAST-AI-Research/TripoSG.git third_party/TripoSG
  EP=$(make_env triposg)
  install_torch "$EP"
  "$EP" -m pip install -r third_party/TripoSG/requirements.txt
  echo "[OK] TripoSG installed -> python: $ROOT/envs/triposg/bin/python"
fi

echo
echo "Done. Next steps:"
echo "  1. Edit server/models.yaml — set the 'python:' path for each installed backend (shown above)."
echo "  2. (optional) .venv/bin/python scripts/download_weights.py --model trellis2"
echo "  3. ./scripts/run.sh   then open http://127.0.0.1:8420"
