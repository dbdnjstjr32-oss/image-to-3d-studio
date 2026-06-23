# REST API Reference

Base URL: `http://127.0.0.1:8420` (single-user service, no authentication).
The web UI at `/` is a thin client of exactly this API.

---

## System

### `GET /api/health`
```json
{ "status": "ok",
  "gpu": { "cuda_available": true,
           "gpus": [{ "name": "NVIDIA GeForce RTX 4090",
                      "vram_total_mb": 24564, "vram_free_mb": 23800,
                      "driver": "560.94" }] } }
```

### `GET /api/models`
Lists enabled adapters with capabilities and install status.
```json
[ { "id": "trellis2", "name": "TRELLIS.2-4B (Microsoft)",
    "license": "MIT", "homepage": "https://github.com/microsoft/TRELLIS.2",
    "multi_image": true, "max_images": 8, "textured": true,
    "min_vram_gb": 16.0, "default": true,
    "available": false,
    "unavailable_reason": "Model repository not found at 'third_party/TRELLIS.2'. Run the install script for this adapter." } ]
```

---

## Jobs

### `POST /api/jobs` — create a generation job
`multipart/form-data`:

| field | type | notes |
|---|---|---|
| `images` | file, repeatable | PNG/JPEG/WebP, ≤50 MB each, ≤32 files |
| `model_id` | text | one of `GET /api/models` ids |
| `params` | text (JSON) | see below, all fields optional |

`params` JSON:
```json
{ "seed": 0,                  // 0 = random
  "quality": "max",           // draft | standard | max
  "texture": true,
  "remove_background": true,
  "align_images": true,       // silhouette crop/center/scale normalization
  "repair": true,             // watertight repair (pymeshfix ladder)
  "remesh": "off",            // off | isotropic (pymeshlab)
  "target_faces": 0,          // 0 = native density
  "max_condition_views": 0,   // 0 = adapter default; diverse subset is
                              // auto-selected when more images are uploaded
  "view_tags": ["front", "back", "auto"],   // parallel to images
  "adapter_overrides": {} }
```

```bash
curl -X POST http://127.0.0.1:8420/api/jobs \
  -F "images=@front.jpg" -F "images=@back.jpg" -F "images=@side.jpg" \
  -F "model_id=trellis2" \
  -F 'params={"quality":"max","view_tags":["front","back","left"]}'
```
→ `201` with a job object (below). Errors: `404` unknown model, `409` model
not installed, `413` file too large, `422` validation.

### `GET /api/jobs` — list (newest first)
### `GET /api/jobs/{id}` — poll status
```json
{ "id": "a1b2c3d4e5f6", "model_id": "trellis2",
  "status": "running",        // queued|running|completed|failed|canceling|canceled
  "stage": "generate", "progress": 0.42,
  "message": "Sampling structured latents (1536^3, seed 7, 3 view(s))",
  "error": "", "images": ["01.jpg","02.jpg","03.jpg"],
  "params": { "...": "..." },
  "created_at": 1781234567.0, "started_at": 1781234568.0, "finished_at": null }
```

### `DELETE /api/jobs/{id}`
Cancels the job if queued/running, otherwise deletes it and its files. `204`.

### `GET /api/jobs/{id}/log` — full worker log (text/plain)
### `GET /api/jobs/{id}/input/{n}` — n-th uploaded image (1-based)

---

## Results

### `GET /api/jobs/{id}/preview.glb`
Canonical generated model (textured GLB when the backend supports it).

### `GET /api/jobs/{id}/validation`
Printability report produced after postprocessing:
```json
{ "passed": true,
  "checks": { "watertight": true, "winding_consistent": true,
              "positive_volume": true, "no_degenerate_faces": true,
              "no_duplicate_faces": true, "single_solid": true },
  "warnings": [],
  "metrics": { "faces": 482133, "vertices": 241069, "components": 1,
               "volume": 0.0721, "extents": [0.62, 0.98, 0.55],
               "euler_number": 2 },
  "repair": { "requested": true, "was_watertight": false,
              "steps": ["pymeshfix"], "now_watertight": true },
  "remesh": { "requested": false } }
```

### `GET /api/jobs/{id}/export/{fmt}`
`fmt` ∈ `stl | 3mf | obj | glb | step`. Query params:

| param | default | applies to | meaning |
|---|---|---|---|
| `size_mm` | `100` | stl, 3mf, step | scale so longest dimension = N mm, place on build plate (Z≥0) |
| `target_faces` | `0` | stl, 3mf, step | decimate to N faces (0 = keep; STEP caps at 50k by default) |

Format semantics:
- **glb** — native units, textures preserved (byte-identical to preview).
- **obj** — textured models are delivered as a ZIP (`model.obj` + `.mtl` +
  textures); untextured models as a single `.obj`.
- **stl** — binary STL, millimeters by slicer convention, geometry only.
- **3mf** — core-spec 3MF, `unit="millimeter"`, geometry only.
- **step** — *faceted* STEP (each triangle a planar face, sewn to a solid),
  millimeters. Requires an OpenCascade binding in the server env
  (`pip install cadquery-ocp`); otherwise the endpoint returns **501** with
  install instructions.

STL/3MF/STEP responses are validated before delivery and carry
`X-Mesh-Valid` / `X-Mesh-Watertight` headers; the full report is the
`/validation` endpoint.

```bash
curl -OJ "http://127.0.0.1:8420/api/jobs/a1b2c3d4e5f6/export/3mf?size_mm=120"
```
