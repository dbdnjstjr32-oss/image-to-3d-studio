"""REST API. See docs/API.md for the reference with examples."""

import json
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import ValidationError

from . import db
from .config import settings
from .gpu import gpu_info
from .schemas import GenerationParamsIn, JobOut, ModelOut

router = APIRouter(prefix="/api")

ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
EXPORT_FORMATS = ("stl", "3mf", "obj", "glb", "step")


def _registry(request: Request):
    return request.app.state.registry


def _runner(request: Request):
    return request.app.state.runner


# ----------------------------------------------------------------- system
@router.get("/health")
def health() -> dict:
    return {"status": "ok", "gpu": gpu_info()}


@router.get("/models", response_model=list[ModelOut])
def models(request: Request) -> list[ModelOut]:
    return [ModelOut(**entry) for entry in _registry(request).list_models()]


# ------------------------------------------------------------------- jobs
@router.post("/jobs", response_model=JobOut, status_code=201)
async def create_job(
    request: Request,
    images: list[UploadFile],
    model_id: str = Form(...),
    params: str = Form(default="{}"),
) -> JobOut:
    registry = _registry(request)
    entry = registry.get(model_id)
    if entry is None:
        raise HTTPException(404, f"Unknown model '{model_id}'.")
    if not entry["available"]:
        raise HTTPException(409, f"Model '{model_id}' is not installed: "
                                 f"{entry['unavailable_reason']}")

    if not images:
        raise HTTPException(422, "At least one image is required.")
    limit = min(settings.max_images, entry["max_images"])
    if len(images) > limit:
        raise HTTPException(422, f"Model '{model_id}' accepts at most {limit} image(s).")
    if len(images) > 1 and not entry["multi_image"]:
        raise HTTPException(422, f"Model '{model_id}' is single-image; "
                                 "send one image or pick a multi-view model.")

    try:
        parsed = GenerationParamsIn(**json.loads(params or "{}"))
    except (ValueError, ValidationError) as exc:
        raise HTTPException(422, f"Invalid params: {exc}") from exc

    job_id = uuid.uuid4().hex[:12]
    input_dir = db.job_dir(job_id) / "input"
    input_dir.mkdir(parents=True, exist_ok=True)

    names: list[str] = []
    max_bytes = settings.max_upload_mb * 1024 * 1024
    for i, up in enumerate(images, start=1):
        if up.content_type not in ALLOWED_IMAGE_TYPES:
            shutil.rmtree(db.job_dir(job_id), ignore_errors=True)
            raise HTTPException(422, f"Unsupported type '{up.content_type}' "
                                     f"for '{up.filename}'. Use PNG/JPEG/WebP.")
        data = await up.read()
        if len(data) > max_bytes:
            shutil.rmtree(db.job_dir(job_id), ignore_errors=True)
            raise HTTPException(413, f"'{up.filename}' exceeds "
                                     f"{settings.max_upload_mb} MB.")
        ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
        name = f"{i:02d}{ext[up.content_type]}"
        (input_dir / name).write_bytes(data)
        names.append(name)

    job_spec = {"job_id": job_id, "model_id": model_id,
                "params": parsed.model_dump(), "images": names}
    (db.job_dir(job_id) / "job.json").write_text(
        json.dumps(job_spec, indent=2), encoding="utf-8")

    job = db.create_job(job_id, model_id, parsed.model_dump(), names)
    return JobOut(**job)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs() -> list[JobOut]:
    return [JobOut(**j) for j in db.list_jobs()]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str) -> JobOut:
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return JobOut(**job)


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(request: Request, job_id: str) -> None:
    job = db.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    if job["status"] in ("queued", "running"):
        _runner(request).request_cancel(job_id)
        db.update_job(job_id, status="canceling")
        return
    db.delete_job(job_id)
    shutil.rmtree(db.job_dir(job_id), ignore_errors=True)


@router.get("/jobs/{job_id}/log", response_class=PlainTextResponse)
def job_log(job_id: str) -> str:
    path = db.job_dir(job_id) / "job.log"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


@router.get("/jobs/{job_id}/input/{index}")
def job_input_image(job_id: str, index: int) -> FileResponse:
    job = db.get_job(job_id)
    if job is None or index < 1 or index > len(job["images"]):
        raise HTTPException(404, "Image not found.")
    path = db.job_dir(job_id) / "input" / job["images"][index - 1]
    if not path.exists():
        raise HTTPException(404, "Image not found.")
    return FileResponse(path)


# ---------------------------------------------------------------- results
@router.get("/jobs/{job_id}/preview.glb")
def preview(job_id: str) -> FileResponse:
    path = db.job_dir(job_id) / "output" / "model.glb"
    if not path.exists():
        raise HTTPException(404, "No model generated yet.")
    return FileResponse(path, media_type="model/gltf-binary",
                        filename=f"{job_id}.glb")


@router.get("/jobs/{job_id}/validation")
def job_validation(job_id: str) -> dict:
    """Printability report produced by postprocessing (validation.json)."""
    path = db.job_dir(job_id) / "output" / "validation.json"
    if not path.exists():
        raise HTTPException(404, "No validation report yet.")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/jobs/{job_id}/export/{fmt}")
def export(job_id: str, fmt: str, size_mm: float = 100.0,
           target_faces: int = 0) -> FileResponse:
    fmt = fmt.lower()
    if fmt not in EXPORT_FORMATS:
        raise HTTPException(422, f"Format must be one of {EXPORT_FORMATS}.")
    output_dir = db.job_dir(job_id) / "output"
    if not (output_dir / "model.glb").exists():
        raise HTTPException(404, "No model generated yet.")

    # Heavy imports kept lazy so the control plane stays light.
    from pipeline.exporters import (ExportUnavailable, export_job,
                                    export_validation)

    try:
        path = export_job(output_dir, fmt, size_mm=size_mm,
                          target_faces=target_faces or None)
    except ExportUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Export failed: {exc}") from exc

    headers = {}
    report = export_validation(path)
    if report is not None:
        headers["X-Mesh-Valid"] = "true" if report.get("passed") else "false"
        headers["X-Mesh-Watertight"] = \
            "true" if report["checks"].get("watertight") else "false"

    media = {
        "stl": "model/stl",
        "3mf": "model/3mf",
        "obj": "application/octet-stream",
        "glb": "model/gltf-binary",
        "step": "application/step",
    }[fmt]
    return FileResponse(path, media_type=media, headers=headers,
                        filename=f"model_{job_id}{Path(path).suffix}")
