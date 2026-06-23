"""Watertight repair and remeshing for print-ready geometry.

Repair ladder (each step only runs if the mesh still isn't watertight):
  1. trimesh basics      — handled earlier in postprocess.clean_mesh
  2. pymeshfix           — MeshFix algorithm: closes holes, removes
                           self-intersections, rebuilds a manifold surface
  3. trimesh fill_holes  — last-resort triangle fan filling

Remeshing (optional, params.remesh == "isotropic") uses PyMeshLab's
isotropic explicit remeshing to produce uniform, well-shaped triangles —
useful before decimation or when generators emit sliver-heavy surfaces.

Both heavy dependencies degrade gracefully: if missing, the step is skipped
and the validation report says so.
"""

import trimesh


def make_watertight(mesh: trimesh.Trimesh,
                    progress=None) -> tuple[trimesh.Trimesh, dict]:
    report: dict = {"was_watertight": bool(mesh.is_watertight), "steps": []}
    if mesh.is_watertight:
        return mesh, report

    try:
        import pymeshfix
        if progress:
            progress("postprocess", 0.91, "Repairing mesh (pymeshfix)")
        fixer = pymeshfix.MeshFix(mesh.vertices, mesh.faces)
        try:
            fixer.repair(joincomp=True, remove_smallest_components=False)
        except TypeError:  # older pymeshfix signatures
            fixer.repair()
        # 0.18+ exposes points/faces; older releases used v/f.
        verts = getattr(fixer, "points", None)
        tris = getattr(fixer, "faces", None)
        if verts is None or tris is None:
            verts, tris = fixer.v, fixer.f
        fixed = trimesh.Trimesh(vertices=verts, faces=tris, process=True)
        if len(fixed.faces) > 0:
            mesh = fixed
            report["steps"].append("pymeshfix")
    except ImportError:
        report["steps"].append("pymeshfix-unavailable")
    except Exception as exc:  # noqa: BLE001 — repair must never kill the job
        report["steps"].append(f"pymeshfix-failed: {exc}")

    if not mesh.is_watertight:
        trimesh.repair.fill_holes(mesh)
        report["steps"].append("fill_holes")

    trimesh.repair.fix_normals(mesh)
    report["now_watertight"] = bool(mesh.is_watertight)
    return mesh, report


def isotropic_remesh(mesh: trimesh.Trimesh, *, target_edge_pct: float = 1.0,
                     iterations: int = 3,
                     progress=None) -> tuple[trimesh.Trimesh, dict]:
    report: dict = {"requested": True}
    try:
        import pymeshlab
    except ImportError:
        report["skipped"] = "pymeshlab not installed"
        return mesh, report

    if progress:
        progress("postprocess", 0.93,
                 f"Isotropic remeshing ({len(mesh.faces):,} faces)")
    try:
        ms = pymeshlab.MeshSet()
        ms.add_mesh(pymeshlab.Mesh(mesh.vertices, mesh.faces))
        # API rename across pymeshlab versions.
        pct_cls = getattr(pymeshlab, "PercentageValue",
                          getattr(pymeshlab, "Percentage", None))
        ms.meshing_isotropic_explicit_remeshing(
            targetlen=pct_cls(target_edge_pct), iterations=iterations)
        current = ms.current_mesh()
        remeshed = trimesh.Trimesh(vertices=current.vertex_matrix(),
                                   faces=current.face_matrix(), process=True)
        if len(remeshed.faces) > 0:
            report["faces_before"] = int(len(mesh.faces))
            report["faces_after"] = int(len(remeshed.faces))
            return remeshed, report
        report["skipped"] = "remesh produced empty mesh"
    except Exception as exc:  # noqa: BLE001
        report["skipped"] = f"remesh failed: {exc}"
    return mesh, report
