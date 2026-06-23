"""Worker entry point — runs exactly one job, then exits.

Launched by the server's JobRunner as a subprocess (possibly with a different
Python interpreter than the server, see models.yaml `python:`). Deliberately
imports nothing from `app/` so per-adapter environments only need
requirements-worker.txt plus their model dependencies.

Contract with the server:
  * reads  <job-dir>/job.json                  (model_id, params, image names)
  * writes <job-dir>/progress.json             (stage, progress, message)
  * writes <job-dir>/output/model.glb          (canonical preview/export)
  * writes <job-dir>/output/geometry.ply       (clean geometry for STL/3MF)
  * exit code 0 on success
"""

import argparse
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from adapters.registry import Registry  # noqa: E402
from pipeline.params import GenerationParams  # noqa: E402


class ProgressWriter:
    """Atomically rewrites progress.json; also mirrors to stdout (job.log)."""

    def __init__(self, job_dir: Path) -> None:
        self._path = job_dir / "progress.json"

    def __call__(self, stage: str, progress: float, message: str = "") -> None:
        payload = {"stage": stage, "progress": max(0.0, min(1.0, progress)),
                   "message": message}
        fd, tmp = tempfile.mkstemp(dir=str(self._path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp, self._path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        print(f"[{stage}] {progress * 100:5.1f}% {message}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-dir", required=True)
    args = parser.parse_args()

    job_dir = Path(args.job_dir)
    spec = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    progress = ProgressWriter(job_dir)

    params = GenerationParams.from_dict(spec.get("params", {}))
    images = [job_dir / "input" / name for name in spec["images"]]
    output_dir = job_dir / "output"
    work_dir = job_dir / "work"
    output_dir.mkdir(exist_ok=True)
    work_dir.mkdir(exist_ok=True)

    config_path = os.environ.get("I23D_MODELS_CONFIG",
                                 str(SERVER_DIR / "models.yaml"))
    registry = Registry(Path(config_path))

    progress("preprocess", 0.0, "Preparing input images")
    from pipeline import preprocess  # noqa: PLC0415
    images = preprocess.prepare_images(
        images, work_dir / "preprocessed",
        remove_background=params.remove_background,
        align=params.align_images, progress=progress)

    adapter = registry.create_adapter(spec["model_id"])
    print(f"DEBUG: sys.executable is {sys.executable}", flush=True)
    progress("generate", 0.05, f"Running {spec['model_id']}")
    result = adapter.generate(images=images, workdir=work_dir,
                              params=params, progress=progress)

    progress("postprocess", 0.9, "Cleaning mesh and writing outputs")
    from pipeline import postprocess  # noqa: PLC0415
    postprocess.finalize(result.mesh_path, output_dir,
                         textured=result.textured, params=params,
                         progress=progress)

    progress("done", 1.0, "Completed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 — full traceback into job.log
        traceback.print_exc()
        sys.exit(1)
