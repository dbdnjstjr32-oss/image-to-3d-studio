# Image → 3D Studio

Self-hosted, single-user service that turns photos of an object — 1 to 32
images from different angles — into a complete, watertight, print-ready 3D
mesh, exportable as **STL, 3MF, OBJ, GLB and (faceted) STEP**. Built around
the strongest open-source image-to-3D models available in mid-2026, behind a
pluggable adapter layer so backends can be swapped as the field moves.

```
photos ──▶ matting + alignment ──▶ generation backend ──▶ repair + validation ──▶ preview + export
            (rembg, silhouette     (TripoSG / Hunyuan3D /   (watertight, remesh,   (Three.js viewer,
             normalize, view        TRELLIS.2 — models.yaml) decimate, validate)    GLB·OBJ·STL·3MF·STEP)
             auto-selection)
```

<div align="center">

<img src="docs/media/demo.gif" alt="Image to 3D Studio 메시 생성 및 3D 뷰어 데모" width="100%" />

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/media/studio_idle.png" alt="이미지 업로드 및 모델·옵션 선택" width="100%" /><br/>
      <sub><b>이미지 업로드 · 모델/품질/리메싱 설정</b></sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/media/studio_3d.png" alt="생성된 3D 메시 프리뷰 및 프린트 검증" width="100%" /><br/>
      <sub><b>Three.js 3D 뷰어 · Watertight 출력 검증 · STL/3MF/STEP</b></sub>
    </td>
  </tr>
</table>

</div>

## Model stack

Tuned for the primary deployment target: **RTX 5070 (Blackwell) / 8 GB VRAM**.

| Backend | Why it's here | Input | VRAM |
|---|---|---|---|
| **TripoSG** (default on 8 GB) | MIT, excellent geometry in fp16 on 8 GB (no texture) | 1 image | 8 GB |
| **Hunyuan3D-2mv** (mini) | Labeled front/back/left/right views on 8 GB¹ | 1–4 images | ~6 GB |
| **TRELLIS.2-4B** (upgrade) | Best overall quality + PBR textures, MIT, multi-image — needs a ≥16 GB GPU | 1–32 images² | 16–24 GB |
| **Hunyuan3D-2.1** (upgrade) | Best PBR texture painting¹ | 1 image | 10–29 GB |
| mock | CPU-only end-to-end test backend | any | none |

² Uploads beyond the conditioning budget are reduced automatically to the
most visually diverse subset (default 8 views).

¹ Tencent's community license has territorial exclusions (EU/UK/South Korea
at time of writing) — see [docs/MODEL_COMPARISON.md](docs/MODEL_COMPARISON.md)
for the full evaluation and selection rationale.

## Quick start

**Docker (recommended — all backends, Linux or Windows+WSL2):**
```bash
docker compose -f docker/docker-compose.yml up -d --build
# → http://127.0.0.1:8420
```

**Native, smallest possible start (any OS, no GPU needed):**
```bash
# Linux/WSL2                              # Windows PowerShell
./scripts/install.sh                      .\scripts\install.ps1
./scripts/run.sh                          .\scripts\run.ps1
```
Open <http://127.0.0.1:8420>, drop an image, pick **Mock** and verify the
whole chain. Then install the real 8 GB-friendly backends:
```bash
./scripts/install.sh --triposg --hunyuan3d2mv     # (--trellis2 needs >=16 GB GPU)
```
and point each `python:` entry in [server/models.yaml](server/models.yaml)
at the printed venv. PyTorch installs as **cu128** (required for Blackwell /
RTX 50-series). Full instructions: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Using it

1. **Upload** 1–32 photos of the object (different angles help; consistent
   lighting and full silhouette coverage help more). Images are auto-matted
   and aligned (cropped/centered/scale-normalized); multi-view backends pick
   the most diverse subset automatically. Optionally tag views as
   front/back/left/right — that's what drives Hunyuan3D-2mv.
2. **Pick model + quality.** `max` is the default (this service optimizes
   quality over speed). On 8 GB keep **Generate texture off** — texture
   painting stages need bigger GPUs; geometry quality is unaffected.
3. **Generate.** Jobs queue and run one at a time on the GPU; progress,
   stage and logs stream into the UI.
4. **Check printability.** Every mesh goes through watertight repair
   (pymeshfix), optional isotropic remeshing, decimation, and a validation
   report (watertight · winding · volume · degenerate faces) shown in the UI.
5. **Preview** in the interactive Three.js viewer (orbit, wireframe,
   auto-rotate); **export** STL/3MF/STEP (scaled to target mm, plated,
   validated) or OBJ/GLB (native units, textures). STEP needs an optional
   OpenCascade binding (`pip install cadquery-ocp`) and is faceted, not
   parametric CAD.

Everything is also scriptable — see [docs/API.md](docs/API.md):
```bash
curl -X POST localhost:8420/api/jobs -F images=@front.jpg -F images=@back.jpg \
     -F model_id=trellis2 -F 'params={"quality":"max"}'
curl -OJ localhost:8420/api/jobs/<id>/export/3mf?size_mm=120
```

## Swapping in next year's model

One adapter file + one YAML entry; the server, pipeline, UI and API don't
change. The contract and a worked guide are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Repository map

| Path | Contents |
|---|---|
| `server/app/` | FastAPI control plane (no GPU deps) |
| `server/worker/` | per-job subprocess entry point |
| `server/adapters/` | model integrations + `models.yaml` registry |
| `server/pipeline/` | preprocess · postprocess · STL/3MF/OBJ/GLB exporters |
| `server/webui/` | static web UI (drag-drop, 3D preview) |
| `scripts/` | install (win/linux), run, weight pre-download |
| `docker/` | CUDA image + compose |
| `docs/` | model evaluation · API · architecture · deployment |
| `tests/` | exporter + API tests (`pytest tests/`) |

## Notes

- GPU: NVIDIA CUDA preferred and auto-used; without one, only the mock
  backend runs (by design — CPU inference of these models is impractical).
- No authentication: bind stays on `127.0.0.1` unless you opt out.
- Weights/jobs live under `data/` (gitignored, relocatable via
  `I23D_DATA_DIR`).
