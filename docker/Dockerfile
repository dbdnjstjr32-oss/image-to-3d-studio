# Image -> 3D Studio - GPU inference image.
#
# Includes the control plane plus the TRELLIS.2 (primary) and Hunyuan3D-2.1
# backends in dedicated virtualenvs. Build is heavy (CUDA extension
# compilation + large wheels); expect 30-60 min and a ~30 GB image.
#
#   docker build -f docker/Dockerfile -t img23d .
#   docker compose -f docker/docker-compose.yml up -d
#
# Trim it by build-arg, e.g. only TRELLIS.2:
#   docker build --build-arg WITH_HUNYUAN=0 -f docker/Dockerfile -t img23d .

FROM nvidia/cuda:12.8.1-cudnn-devel-ubuntu22.04

ARG WITH_TRELLIS2=1
ARG WITH_HUNYUAN=1
# Includes 12.0 (Blackwell / RTX 50-series); trim to your card to build faster.
ARG TORCH_CUDA_ARCH_LIST="8.0;8.6;8.9;9.0;12.0"
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu128

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    TORCH_CUDA_ARCH_LIST=${TORCH_CUDA_ARCH_LIST}

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.10 python3.10-venv python3.10-dev python3-pip \
        git git-lfs wget curl build-essential ninja-build cmake \
        libgl1 libglib2.0-0 libegl1 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server/ /app/server/
COPY scripts/ /app/scripts/
COPY docker/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh /app/scripts/*.sh

# ---------------------------------------------------------------- core ----
RUN python3.10 -m venv /app/.venv \
    && /app/.venv/bin/pip install --no-cache-dir --upgrade pip \
    && /app/.venv/bin/pip install --no-cache-dir -r /app/server/requirements.txt

# ------------------------------------------------------------ TRELLIS.2 ---
RUN if [ "$WITH_TRELLIS2" = "1" ]; then \
      git clone -b main --recursive https://github.com/microsoft/TRELLIS.2.git /app/third_party/TRELLIS.2 \
      && python3.10 -m venv /app/envs/trellis2 \
      && /app/envs/trellis2/bin/pip install --no-cache-dir --upgrade pip \
      && /app/envs/trellis2/bin/pip install --no-cache-dir \
           torch torchvision --index-url ${TORCH_INDEX} \
      && /app/envs/trellis2/bin/pip install --no-cache-dir -r /app/server/requirements-worker.txt \
      && cd /app/third_party/TRELLIS.2 \
      && . /app/envs/trellis2/bin/activate \
      && ./setup.sh --basic --flash-attn --nvdiffrast --nvdiffrec --cumesh --o-voxel --flexgemm ; \
    fi

# --------------------------------------------------------- Hunyuan3D-2.1 --
RUN if [ "$WITH_HUNYUAN" = "1" ]; then \
      git clone --depth 1 https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1.git /app/third_party/Hunyuan3D-2.1 \
      && python3.10 -m venv /app/envs/hunyuan3d21 \
      && /app/envs/hunyuan3d21/bin/pip install --no-cache-dir --upgrade pip \
      && /app/envs/hunyuan3d21/bin/pip install --no-cache-dir \
           torch torchvision --index-url ${TORCH_INDEX} \
      && /app/envs/hunyuan3d21/bin/pip install --no-cache-dir -r /app/server/requirements-worker.txt \
      && /app/envs/hunyuan3d21/bin/pip install --no-cache-dir -r /app/third_party/Hunyuan3D-2.1/requirements.txt \
      && cd /app/third_party/Hunyuan3D-2.1/hy3dpaint/custom_rasterizer \
      && /app/envs/hunyuan3d21/bin/pip install --no-cache-dir -e . \
      && cd /app/third_party/Hunyuan3D-2.1/hy3dpaint/DifferentiableRenderer \
      && bash compile_mesh_painter.sh \
      && mkdir -p /app/third_party/Hunyuan3D-2.1/hy3dpaint/ckpt \
      && wget -q https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth \
           -P /app/third_party/Hunyuan3D-2.1/hy3dpaint/ckpt ; \
    fi

ENV I23D_HOST=0.0.0.0 \
    I23D_PORT=8420 \
    I23D_DATA_DIR=/data \
    HF_HOME=/data/weights/hf

EXPOSE 8420
VOLUME ["/data"]
ENTRYPOINT ["/app/entrypoint.sh"]
