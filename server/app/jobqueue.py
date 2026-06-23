"""Job queue: a single background thread that runs queued jobs one at a time.

Each job executes in a fresh worker subprocess (`python -m worker.run_job`).
This buys three things:
  * VRAM is fully released between jobs — no fragmentation, no leaks.
  * A crashing model (OOM, segfault in a CUDA op) cannot take the server down.
  * The subprocess interpreter is configurable per adapter (models.yaml
    `python:`), so models with conflicting dependencies live in separate envs.

The worker reports progress by atomically rewriting `progress.json` inside the
job directory; this thread folds that into the jobs table about once a second.
"""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import db
from .config import SERVER_DIR, settings

POLL_INTERVAL = 0.5


def read_progress(jdir: Path) -> dict:
    try:
        return json.loads((jdir / "progress.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _tail(path: Path, lines: int = 30) -> str:
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
        return "\n".join(content.splitlines()[-lines:])
    except OSError:
        return ""


class JobRunner(threading.Thread):
    def __init__(self, registry) -> None:
        super().__init__(name="job-runner", daemon=True)
        self._registry = registry
        self._stop = threading.Event()
        self._cancel_requested: set[str] = set()
        self._lock = threading.Lock()

    def stop(self) -> None:
        self._stop.set()

    def request_cancel(self, job_id: str) -> None:
        with self._lock:
            self._cancel_requested.add(job_id)

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        # Recover jobs left 'running' by an unclean shutdown.
        for job in db.list_jobs():
            if job["status"] in ("running", "canceling"):
                db.update_job(job["id"], status="failed",
                              error="Server restarted while the job was running.")
        while not self._stop.is_set():
            job = db.next_queued_job()
            if job is None:
                self._stop.wait(POLL_INTERVAL)
                continue
            try:
                self._execute(job)
            except Exception as exc:  # noqa: BLE001 — queue must survive anything
                db.update_job(job["id"], status="failed", error=str(exc),
                              finished_at=time.time())

    # -------------------------------------------------------------- execute
    def _execute(self, job: dict) -> None:
        job_id = job["id"]
        jdir = db.job_dir(job_id)
        log_path = jdir / "job.log"

        python_exe = self._registry.python_for(job["model_id"]) or sys.executable

        env = os.environ.copy()
        env["PYTHONPATH"] = str(SERVER_DIR) + os.pathsep + env.get("PYTHONPATH", "")
        env["PYTHONUNBUFFERED"] = "1"
        env["I23D_MODELS_CONFIG"] = str(settings.models_config)
        env["I23D_DATA_DIR"] = str(settings.data_dir)
        # Keep model weights inside the project data dir unless the user
        # already manages their own HF cache location.
        env.setdefault("HF_HOME", str(settings.weights_dir / "hf"))

        db.update_job(job_id, status="running", started_at=time.time(),
                      stage="starting", progress=0.0, message="")

        with open(log_path, "a", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [python_exe, "-m", "worker.run_job", "--job-dir", str(jdir)],
                cwd=str(SERVER_DIR), env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            while proc.poll() is None:
                with self._lock:
                    cancel = job_id in self._cancel_requested
                if cancel or self._stop.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    db.update_job(job_id, status="canceled",
                                  finished_at=time.time(), message="Canceled by user.")
                    with self._lock:
                        self._cancel_requested.discard(job_id)
                    return
                p = read_progress(jdir)
                if p:
                    db.update_job(job_id,
                                  stage=p.get("stage", ""),
                                  progress=float(p.get("progress", 0.0)),
                                  message=p.get("message", ""))
                time.sleep(POLL_INTERVAL)

        ok = proc.returncode == 0 and (jdir / "output" / "model.glb").exists()
        if ok:
            db.update_job(job_id, status="completed", stage="done", progress=1.0,
                          finished_at=time.time(), message="")
        else:
            err = _tail(log_path) or f"Worker exited with code {proc.returncode}."
            db.update_job(job_id, status="failed", error=err,
                          finished_at=time.time())
