"""Exporter tests: every advertised format must produce a loadable file."""

import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from pipeline.exporters import (ExportUnavailable, export_job,  # noqa: E402
                                write_3mf)
from pipeline.params import GenerationParams  # noqa: E402
from pipeline.postprocess import finalize  # noqa: E402
from pipeline.validation import validate_mesh  # noqa: E402


def _has_occ() -> bool:
    try:
        import OCP  # noqa: F401
        return True
    except ImportError:
        pass
    try:
        import OCC.Core  # noqa: F401
        return True
    except ImportError:
        return False


@pytest.fixture()
def job_output(tmp_path: Path) -> Path:
    """Simulate a completed untextured job (box mesh) through postprocess."""
    mesh = trimesh.creation.box(extents=(1.0, 2.0, 0.5))
    raw = tmp_path / "raw.ply"
    mesh.export(raw)
    out = tmp_path / "output"
    finalize(raw, out, textured=False, params=GenerationParams(),
             progress=lambda *a: None)
    return out


def test_finalize_outputs(job_output: Path):
    assert (job_output / "model.glb").exists()
    assert (job_output / "geometry.ply").exists()
    assert (job_output / "stats.json").exists()
    assert (job_output / "validation.json").exists()


def test_validation_report(job_output: Path):
    report = json.loads((job_output / "validation.json").read_text())
    assert report["passed"] is True
    assert report["checks"]["watertight"] is True
    assert report["metrics"]["faces"] > 0
    assert report["repair"]["requested"] is True


def test_validate_mesh_flags_open_mesh():
    sphere = trimesh.creation.icosphere(subdivisions=2)
    open_mesh = trimesh.Trimesh(vertices=sphere.vertices,
                                faces=sphere.faces[:-30], process=False)
    report = validate_mesh(open_mesh)
    assert report["passed"] is False
    assert report["checks"]["watertight"] is False
    assert report["warnings"]


def test_repair_closes_open_mesh(tmp_path: Path):
    sphere = trimesh.creation.icosphere(subdivisions=3)
    open_mesh = trimesh.Trimesh(vertices=sphere.vertices,
                                faces=sphere.faces[:-40], process=False)
    raw = tmp_path / "open.ply"
    open_mesh.export(raw)
    out = tmp_path / "output"
    finalize(raw, out, textured=False,
             params=GenerationParams(repair=True),
             progress=lambda *a: None)
    report = json.loads((out / "validation.json").read_text())
    assert report["checks"]["watertight"] is True


def test_glb_export(job_output: Path):
    path = export_job(job_output, "glb")
    loaded = trimesh.load(path)
    assert loaded is not None


def test_stl_export_scaled(job_output: Path):
    path = export_job(job_output, "stl", size_mm=120.0)
    mesh = trimesh.load(path)
    assert pytest.approx(max(mesh.extents), rel=1e-3) == 120.0
    assert mesh.bounds[0][2] >= -1e-6  # plated: sits on Z=0
    assert mesh.is_watertight


def test_obj_export(job_output: Path):
    path = export_job(job_output, "obj")
    mesh = trimesh.load(path)
    assert len(mesh.faces) > 0


def test_3mf_export_structure(job_output: Path):
    path = export_job(job_output, "3mf", size_mm=80.0)
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "3D/3dmodel.model" in names
        model = zf.read("3D/3dmodel.model").decode()
        assert 'unit="millimeter"' in model
        assert "<triangle" in model
    # trimesh can read 3MF back — round-trip the geometry.
    loaded = trimesh.load(path)
    geom = loaded.to_mesh() if isinstance(loaded, trimesh.Scene) else loaded
    assert pytest.approx(max(geom.extents), rel=1e-3) == 80.0


def test_stl_validation_sidecar(job_output: Path):
    path = export_job(job_output, "stl", size_mm=50.0)
    sidecar = path.with_suffix(path.suffix + ".validation.json")
    assert sidecar.exists()
    report = json.loads(sidecar.read_text())
    assert report["passed"] is True


def test_step_export_or_graceful(job_output: Path):
    if _has_occ():
        path = export_job(job_output, "step", size_mm=60.0)
        assert path.exists() and path.stat().st_size > 0
        header = path.read_bytes()[:100]
        assert b"ISO-10303" in header  # STEP file magic
    else:
        with pytest.raises(ExportUnavailable):
            export_job(job_output, "step", size_mm=60.0)


def test_3mf_writer_minimal(tmp_path: Path):
    tri = trimesh.creation.icosphere(subdivisions=1)
    out = tmp_path / "s.3mf"
    write_3mf(out, np.asarray(tri.vertices), np.asarray(tri.faces))
    assert zipfile.is_zipfile(out)


def test_decimation(job_output: Path):
    sphere = trimesh.creation.icosphere(subdivisions=4)  # 5120 faces
    raw = job_output.parent / "sphere.ply"
    sphere.export(raw)
    out = job_output.parent / "out2"
    finalize(raw, out, textured=False,
             params=GenerationParams(target_faces=500),
             progress=lambda *a: None)
    mesh = trimesh.load(out / "geometry.ply")
    assert len(mesh.faces) <= 600
