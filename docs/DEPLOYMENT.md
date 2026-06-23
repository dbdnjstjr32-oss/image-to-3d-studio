# Deployment Guide

Three supported paths, in order of recommendation for this project's
quality-first goal:

| Path | Backends available | Difficulty |
|---|---|---|
| **A. Docker on Linux / Windows+WSL2** | all | low (big build) |
| **B. Native Linux / WSL2** | all | medium |
| **C. Native Windows** | mock, TripoSG, Hunyuan3D* | medium-high |

\* Hunyuan3D on native Windows requires Visual Studio Build Tools to compile
its rasterizer; TRELLIS.2 is Linux-only (custom CUDA extensions).

## Hardware

**Primary target: RTX 5070 (Blackwell) / 8 GB VRAM.** The default
configuration in `server/models.yaml` is tuned for it: TripoSG (fp16) as the
default backend and the Hunyuan3D-2mv *mini* variant for labeled multi-view
input. Blackwell needs **cu128** PyTorch wheels — the install scripts and
Dockerfile now use cu128 by default (override with `I23D_TORCH_INDEX` /
`TORCH_INDEX` for older cards).

| GPU VRAM | What works |
|---|---|
| none / non-NVIDIA | mock backend only (pipeline testing) |
| **8 GB (RTX 5070 — target)** | **TripoSG (default); Hunyuan3D-2mv mini (multi-view); keep texture OFF** |
| 12 GB | + Hunyuan3D-2.1 shape-only, full 2mv |
| 16 GB | + TRELLIS.2 at reduced resolution (fp16) |
| 24 GB+ (RTX 4090/5090, A100…) | full stack at maximum quality incl. texture painting |

Disk: ~10 GB weights for the 8 GB stack (TripoSG + 2mv-mini + rembg);
~40 GB if you add TRELLIS.2-4B + Hunyuan3D-2.1. Plus job data.

---

## A. Docker (recommended)

Prereqs: NVIDIA driver ≥ 550, Docker, [NVIDIA Container Toolkit]
(https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
On Windows: install Docker Desktop with the WSL2 backend — GPU passthrough
is built in.

```bash
docker compose -f docker/docker-compose.yml up -d --build   # 30-60 min first build
# open http://127.0.0.1:8420
```

Weights download automatically on first generation into the `data/` volume
(persists across rebuilds). Trim the image with build args
(`WITH_HUNYUAN=0` / `WITH_TRELLIS2=0`) in `docker-compose.yml`.

## B. Native Linux / WSL2

```bash
sudo apt install -y python3.10-venv build-essential git ninja-build cmake libgl1
./scripts/install.sh --trellis2 --hunyuan3d21        # pick your backends
# edit server/models.yaml: set the printed 'python:' path per backend
.venv/bin/python scripts/download_weights.py --all   # optional pre-fetch
./scripts/run.sh                                     # http://127.0.0.1:8420
```

WSL2 note: install the NVIDIA *Windows* driver only — never a Linux driver
inside WSL. `nvidia-smi` inside WSL should work before you start.

## C. Native Windows

```powershell
.\scripts\install.ps1                                  # core (mock backend works immediately)
.\scripts\install.ps1 -TripoSG                         # low-VRAM real backend
.\scripts\install.ps1 -Hunyuan3D21                     # needs VS Build Tools (C++)
# edit server\models.yaml: set 'python:' to the printed envs\...\python.exe
.\scripts\run.ps1                                      # http://127.0.0.1:8420
```

For TRELLIS.2 quality on a Windows machine, use path A or B (WSL2):
`wsl --install`, then follow the Linux steps inside the distro.

---

## Operations

- **Start at boot (Linux)**: systemd unit running `scripts/run.sh`
  (`WorkingDirectory=` the repo, `Restart=on-failure`). Docker path:
  `restart: unless-stopped` is already set.
- **Bind address**: the server listens on `127.0.0.1` by default. To reach
  it from another device on your LAN set `I23D_HOST=0.0.0.0` — there is no
  authentication by design, so do not expose it beyond a trusted network.
- **Storage**: everything mutable lives in `data/` (override with
  `I23D_DATA_DIR`). Back it up or wipe it freely; jobs are self-contained
  directories.
- **Logs**: per-job `data/jobs/<id>/job.log` (also via the API/UI); server
  log on stdout.

## Troubleshooting

| Symptom | Fix |
|---|---|
| RTX 50-series (Blackwell): torch reports `no kernel image` / `sm_120 not supported` | The cu124 wheels the upstream repos pin don't cover Blackwell. Install torch ≥2.7 with cu128 instead: `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128` in the backend's env, then reinstall its compiled extensions so they rebuild against it. |
| Model shows "(not installed)" in UI | The adapter's `repo_dir` is missing — run the matching install flag, then restart. |
| Job fails instantly, log shows `ModuleNotFoundError: trellis2` | `python:` in models.yaml doesn't point at the backend's venv. |
| CUDA OOM in log | Lower quality preset (resolution), disable texture, or pick a smaller backend. The subprocess model means the service itself is unaffected. |
| `nvidia-smi` works but health says no GPU | `nvidia-smi` must be on PATH of the *server* process. |
| First job extremely slow | It's downloading tens of GB of weights — pre-fetch with `scripts/download_weights.py`. |
| rembg download fails offline | `python scripts/download_weights.py --model rembg` while online. |
