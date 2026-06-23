# Architecture

## Overview

```
┌────────────────────────────  browser  ────────────────────────────┐
│  webui/ (vanilla JS + <model-viewer>)                              │
│  upload images · pick model/params · poll jobs · preview · export  │
└──────────────────────────────┬─────────────────────────────────────┘
                               │ REST (docs/API.md)
┌──────────────────────────────▼─────────────────────────────────────┐
│  FastAPI control plane (server/app) — lightweight, NO torch        │
│   routes.py    validation, uploads, exports                        │
│   db.py        SQLite job store (WAL)                              │
│   jobqueue.py  1 worker thread, runs jobs sequentially             │
└──────────────────────────────┬─────────────────────────────────────┘
                               │ subprocess per job
                               │ (interpreter chosen per adapter)
┌──────────────────────────────▼─────────────────────────────────────┐
│  worker/run_job.py  (server env OR envs/<adapter>/ venv)           │
│   pipeline/preprocess   rembg matting, alignment, view selection   │
│   adapters/<model>      TripoSG / Hunyuan3D / TRELLIS.2 / mock     │
│   pipeline/postprocess  clean → repair → remesh → decimate         │
│   pipeline/repair       pymeshfix watertight ladder, pymeshlab     │
│   pipeline/validation   printability report (validation.json)     │
│   pipeline/exporters    GLB · OBJ(+zip) · STL · 3MF · STEP        │
└─────────────────────────────────────────────────────────────────────┘
         data/jobs/<id>/{job.json, input/, work/, output/, job.log}
```

## Key decisions

### Worker subprocess per job
The server process never imports torch. Every job spawns
`python -m worker.run_job --job-dir …`, which exits when done. Consequences:

- **VRAM hygiene** — all GPU memory is returned to the OS between jobs; a
  24 GB card can alternate TRELLIS.2 and Hunyuan jobs without fragmentation.
- **Crash isolation** — a CUDA OOM or native segfault fails one job, not
  the service.
- **Environment isolation** — `models.yaml` can pin a different Python
  interpreter per adapter (`python: envs/trellis2/bin/python`), so model
  stacks with conflicting dependency pins coexist. This is the mechanism
  that makes model upgrades cheap.

Trade-off: weights re-load on every job (tens of seconds). Acceptable under
the quality-over-speed requirement; a keep-warm worker that holds the
pipeline in a long-lived subprocess is the natural future optimization.

### Worker ↔ server contract (filesystem, not RPC)
The subprocess communicates via files in the job directory — `progress.json`
(atomic rewrite) for status, `output/model.glb` + `output/geometry.ply` as
deliverables, exit code for success. No sockets, no serialization layer,
trivially debuggable: you can re-run any job by hand with
`python -m worker.run_job --job-dir data/jobs/<id>`.

### Two output artifacts
`model.glb` is the *visual* canonical result and is never re-processed (a
textured GLB round-trip through mesh cleanup would destroy its materials).
`geometry.ply` is the *manufacturing* artifact: merged, dust-filtered,
hole-filled geometry that STL/3MF exports scale and decimate from.

### SQLite + polling instead of a broker
Single-user, single-GPU: a Redis/Celery stack would add operational surface
for zero benefit. SQLite in WAL mode handles the concurrency that actually
exists (API thread + queue thread + worker subprocess).

## Adding or upgrading a model

1. **Write an adapter** — one file in `server/adapters/`, subclass
   `BaseAdapter` (see `base.py` for the four rules; `mock.py` is the
   smallest example, `trellis2.py` a real one). Keep heavy imports inside
   `generate()`; return a `GenerationResult` pointing at the best mesh the
   model can produce.
2. **Register it** — add an entry in `server/models.yaml` (class path,
   settings, optionally a dedicated `python:` interpreter).
3. **Install its stack** — extend `scripts/install.sh` / `install.ps1`
   with a backend section (clone repo into `third_party/`, create
   `envs/<id>/`, pip install) or do it by hand.

Nothing in the server, worker, pipeline, UI, or API changes: capabilities
(`multi_image`, `max_images`, `textured`, VRAM) are declared in
`AdapterInfo` and the UI adapts automatically. Upstream API drift is
contained in each adapter's small "integration surface" methods.

## Directory layout

```
server/
  app/         FastAPI control plane (config, db, queue, routes)
  worker/      job subprocess entry point (no app/ imports)
  adapters/    base contract + registry + one file per model
  pipeline/    preprocess / postprocess / exporters / params
  webui/       static single-page frontend
  models.yaml  adapter registry (the one file you edit to swap models)
scripts/       install / run / weight download
docker/        CUDA image + compose
data/          jobs, uploads, outputs, HF weight cache   (gitignored)
third_party/   cloned model repos                        (gitignored)
envs/          per-adapter virtualenvs                   (gitignored)
```
