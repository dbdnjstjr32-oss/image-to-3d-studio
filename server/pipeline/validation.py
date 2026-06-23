"""Printability validation for generated geometry.

Runs after postprocessing (stored as output/validation.json) and again on the
actual scaled mesh at STL/3MF export time (sidecar *.validation.json). The
`passed` flag means "a slicer will accept this as a solid": watertight,
consistently wound, positive enclosed volume, no degenerate faces.
"""

import trimesh


def validate_mesh(mesh: trimesh.Trimesh) -> dict:
    degenerate = int(len(mesh.faces) - mesh.nondegenerate_faces().sum())
    duplicates = int(len(mesh.faces) - mesh.unique_faces().sum()) \
        if len(mesh.faces) else 0
    components = mesh.split(only_watertight=False)

    checks = {
        "watertight": bool(mesh.is_watertight),
        "winding_consistent": bool(mesh.is_winding_consistent),
        "positive_volume": bool(mesh.is_watertight and mesh.volume > 0),
        "no_degenerate_faces": degenerate == 0,
        "no_duplicate_faces": duplicates == 0,
        "single_solid": len(components) == 1,
    }

    warnings: list[str] = []
    if not checks["watertight"]:
        warnings.append("Mesh has open boundaries - slicers may mis-slice it. "
                        "Try enabling repair or remeshing.")
    if not checks["winding_consistent"]:
        warnings.append("Inconsistent face winding - normals may flip.")
    if degenerate:
        warnings.append(f"{degenerate} degenerate face(s).")
    if len(components) > 1:
        warnings.append(f"{len(components)} disconnected shells - fine if "
                        "intentional, otherwise increase dust removal.")

    # 'single_solid' and duplicates are informational, not pass/fail.
    passed = all(checks[k] for k in
                 ("watertight", "winding_consistent", "positive_volume",
                  "no_degenerate_faces"))

    return {
        "passed": passed,
        "checks": checks,
        "warnings": warnings,
        "metrics": {
            "faces": int(len(mesh.faces)),
            "vertices": int(len(mesh.vertices)),
            "components": len(components),
            "volume": float(mesh.volume) if mesh.is_watertight else None,
            "extents": [float(x) for x in mesh.extents],
            "euler_number": int(mesh.euler_number),
        },
    }
