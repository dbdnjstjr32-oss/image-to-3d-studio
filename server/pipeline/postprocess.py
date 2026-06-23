"""Mesh finalization.

Order of operations (print-quality oriented):
  clean -> watertight repair -> optional isotropic remesh -> optional
  decimation -> validation

Writes into the job's output/ directory:

  model.glb        canonical result for preview + GLB/OBJ export. If the
                   adapter produced a textured GLB it is preserved
                   byte-for-byte (no texture-destroying round trip);
                   otherwise the cleaned geometry is exported as GLB.
  geometry.ply     cleaned, repaired geometry used for STL/3MF/STEP export.
  stats.json       face/vertex counts, watertightness, bounds.
  validation.json  printability report + repair/remesh logs
                   (see pipeline/validation.py).
"""

import json
import shutil
from pathlib import Path

import numpy as np
import trimesh

from .params import GenerationParams
from .repair import isotropic_remesh, make_watertight
from .validation import validate_mesh

# Connected components smaller than this fraction of the largest component's
# face count are treated as floating debris and removed.
DUST_FRACTION = 0.002


def _merged_geometry(path: Path) -> trimesh.Trimesh:
    loaded = trimesh.load(path)
    if isinstance(loaded, trimesh.Scene):
        if not loaded.geometry:
            raise ValueError(f"No geometry found in {path.name}")
        loaded = loaded.to_mesh()
    return loaded


def clean_mesh(mesh: trimesh.Trimesh, *, target_faces: int | None = None,
               progress=None) -> trimesh.Trimesh:
    mesh = mesh.copy()
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.update_faces(mesh.unique_faces())
    mesh.remove_unreferenced_vertices()

    # Drop dust: tiny disconnected shells from generation noise.
    # trimesh.split() causes OOM on dense meshes by deepcopying every tiny component.
    components = trimesh.graph.connected_components(
        edges=mesh.face_adjacency,
        nodes=np.arange(len(mesh.faces))
    )
    if len(components) > 1:
        biggest = max(len(c) for c in components)
        keep_faces = np.concatenate([c for c in components if len(c) >= max(biggest * DUST_FRACTION, 8)])
        mask = np.zeros(len(mesh.faces), dtype=bool)
        mask[keep_faces] = True
        mesh.update_faces(mask)
        mesh.remove_unreferenced_vertices()

    trimesh.repair.fix_normals(mesh)
    if not mesh.is_watertight:
        trimesh.repair.fill_holes(mesh)

    if target_faces:
        mesh = decimate(mesh, target_faces, progress=progress)
    return mesh


def decimate(mesh: trimesh.Trimesh, target_faces: int,
             progress=None) -> trimesh.Trimesh:
    if not target_faces or len(mesh.faces) <= target_faces:
        return mesh
    if progress:
        progress("postprocess", 0.95,
                 f"Decimating {len(mesh.faces):,} -> {target_faces:,} faces")
    try:
        import fast_simplification
        v, f = fast_simplification.simplify(
            mesh.vertices.astype(np.float32), mesh.faces.astype(np.int32),
            target_count=target_faces)
        return trimesh.Trimesh(vertices=v, faces=f)
    except ImportError:
        return mesh.simplify_quadric_decimation(face_count=target_faces)


def finalize(mesh_path: Path, output_dir: Path, *, textured: bool,
             params: GenerationParams, progress) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    mesh_path = Path(mesh_path)

    geometry = clean_mesh(_merged_geometry(mesh_path))

    repair_report: dict = {"requested": bool(params.repair)}
    if params.repair:
        geometry, ladder = make_watertight(geometry, progress=progress)
        repair_report.update(ladder)

    remesh_report: dict = {"requested": params.remesh == "isotropic"}
    if params.remesh == "isotropic":
        geometry, remesh_log = isotropic_remesh(geometry, progress=progress)
        remesh_report.update(remesh_log)
        trimesh.repair.fix_normals(geometry)

    if params.target_faces:
        geometry = decimate(geometry, params.target_faces, progress=progress)

    geometry.export(output_dir / "geometry.ply")

    canonical = output_dir / "model.glb"
    if textured and mesh_path.suffix.lower() == ".glb":
        shutil.copyfile(mesh_path, canonical)
    elif textured:
        # Textured but not GLB (e.g. OBJ+MTL) — let trimesh repack the scene.
        trimesh.load(mesh_path).export(canonical)
    else:
        geometry.export(canonical)

    progress("postprocess", 0.97, "Validating printability")
    report = validate_mesh(geometry)
    report["repair"] = repair_report
    report["remesh"] = remesh_report
    (output_dir / "validation.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")

    stats = {
        "textured": textured,
        "faces": int(len(geometry.faces)),
        "vertices": int(len(geometry.vertices)),
        "watertight": bool(geometry.is_watertight),
        "extents": [float(x) for x in geometry.extents],
        "source": mesh_path.name,
    }
    (output_dir / "stats.json").write_text(json.dumps(stats, indent=2),
                                           encoding="utf-8")
