"""Format conversion for completed jobs.

Conventions:
  * GLB / OBJ keep the model's native (normalized) units and textures.
    A textured OBJ is delivered as a ZIP containing .obj + .mtl + textures.
  * STL / 3MF / STEP are manufacturing formats: geometry only, scaled so the
    longest dimension equals `size_mm` (1 unit = 1 mm; 3MF declares
    unit="millimeter" explicitly, STL is implicitly mm as slicers assume,
    STEP is written in mm).
  * STL/3MF/STEP exports are validated first; the report is written as a
    `<file>.validation.json` sidecar and surfaced via the API.
  * STEP is *tessellated* (faceted) B-rep — every triangle becomes a planar
    face — not a parametric CAD reconstruction. It needs an OpenCascade
    binding (`pip install cadquery-ocp`, or pythonocc-core via conda) and is
    capped to 50k faces by default to keep files tractable.

Exports are cached under output/exports/ keyed by format + options.
"""

import json
import shutil
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import trimesh

from .postprocess import decimate
from .validation import validate_mesh

STEP_DEFAULT_MAX_FACES = 50_000


class ExportUnavailable(RuntimeError):
    """Raised when a format needs an optional backend that isn't installed."""


# --------------------------------------------------------------------- 3MF
_3MF_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""

_3MF_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


def write_3mf(path: Path, vertices: np.ndarray, faces: np.ndarray,
              title: str = "model") -> None:
    """Minimal spec-compliant 3MF writer (core spec, millimeter units)."""
    verts_xml = "\n".join(
        f'<vertex x="{v[0]:.6f}" y="{v[1]:.6f}" z="{v[2]:.6f}"/>'
        for v in vertices)
    tris_xml = "\n".join(
        f'<triangle v1="{int(f[0])}" v2="{int(f[1])}" v3="{int(f[2])}"/>'
        for f in faces)
    model_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US"
       xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
 <metadata name="Title">{escape(title)}</metadata>
 <metadata name="Application">image-to-3d-studio</metadata>
 <resources>
  <object id="1" type="model">
   <mesh>
    <vertices>
{verts_xml}
    </vertices>
    <triangles>
{tris_xml}
    </triangles>
   </mesh>
  </object>
 </resources>
 <build>
  <item objectid="1"/>
 </build>
</model>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _3MF_CONTENT_TYPES)
        zf.writestr("_rels/.rels", _3MF_RELS)
        zf.writestr("3D/3dmodel.model", model_xml)


# -------------------------------------------------------------------- STEP
def _occ_namespace():
    """Return (module_prefix, shell_cast) for whichever OCCT binding exists."""
    try:
        from OCP.TopoDS import TopoDS  # cadquery-ocp
        return "OCP", TopoDS.Shell_s
    except ImportError:
        pass
    try:
        from OCC.Core.TopoDS import topods  # pythonocc-core
        return "OCC.Core", topods.Shell
    except ImportError:
        raise ExportUnavailable(
            "STEP export requires an OpenCascade binding. Install one with "
            "'pip install cadquery-ocp' (or 'conda install -c conda-forge "
            "pythonocc-core') in the server environment.") from None


def write_step(path: Path, mesh: trimesh.Trimesh) -> None:
    """Faceted STEP writer: triangles -> planar faces -> sewn shell/solid."""
    prefix, shell_cast = _occ_namespace()
    import importlib

    def mod(name):
        return importlib.import_module(f"{prefix}.{name}")

    gp = mod("gp")
    brep = mod("BRepBuilderAPI")
    stepc = mod("STEPControl")
    ifsel = mod("IFSelect")
    topabs = mod("TopAbs")

    sewing = brep.BRepBuilderAPI_Sewing(1e-6)
    points = [gp.gp_Pnt(float(v[0]), float(v[1]), float(v[2]))
              for v in mesh.vertices]
    for a, b, c in mesh.faces:
        polygon = brep.BRepBuilderAPI_MakePolygon(points[a], points[b],
                                                  points[c], True)
        if not polygon.IsDone():
            continue
        face = brep.BRepBuilderAPI_MakeFace(polygon.Wire(), True)
        if face.IsDone():
            sewing.Add(face.Face())
    sewing.Perform()
    shape = sewing.SewedShape()

    if shape.ShapeType() == topabs.TopAbs_SHELL:
        solid_maker = brep.BRepBuilderAPI_MakeSolid(shell_cast(shape))
        if solid_maker.IsDone():
            shape = solid_maker.Solid()

    writer = stepc.STEPControl_Writer()
    writer.Transfer(shape, stepc.STEPControl_AsIs)
    if writer.Write(str(path)) != ifsel.IFSelect_RetDone:
        raise RuntimeError("OpenCascade STEP writer reported failure.")


# ------------------------------------------------------------------ shared
def _load_geometry(output_dir: Path) -> trimesh.Trimesh:
    ply = output_dir / "geometry.ply"
    if ply.exists():
        mesh = trimesh.load(ply)
    else:  # legacy jobs: derive from the canonical GLB
        loaded = trimesh.load(output_dir / "model.glb")
        mesh = loaded.to_mesh() if isinstance(loaded, trimesh.Scene) else loaded
    if not isinstance(mesh, trimesh.Trimesh) or mesh.faces.size == 0:
        raise ValueError("Job has no exportable geometry.")
    return mesh


def _scaled_for_print(mesh: trimesh.Trimesh, size_mm: float,
                      target_faces: int | None) -> trimesh.Trimesh:
    mesh = mesh.copy()
    if target_faces:
        mesh = decimate(mesh, target_faces)
    longest = float(max(mesh.extents))
    if longest > 0 and size_mm > 0:
        mesh.apply_scale(size_mm / longest)
    # Rest on the build plate: Z min at 0, centered in XY.
    bounds = mesh.bounds
    mesh.apply_translation([-(bounds[0][0] + bounds[1][0]) / 2,
                            -(bounds[0][1] + bounds[1][1]) / 2,
                            -bounds[0][2]])
    return mesh


def _write_validation_sidecar(dst: Path, mesh: trimesh.Trimesh) -> None:
    report = validate_mesh(mesh)
    dst.with_suffix(dst.suffix + ".validation.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")


def export_validation(export_path: Path) -> dict | None:
    sidecar = export_path.with_suffix(export_path.suffix + ".validation.json")
    if sidecar.exists():
        return json.loads(sidecar.read_text(encoding="utf-8"))
    return None


# ------------------------------------------------------------------ entry
def export_job(output_dir: Path, fmt: str, *, size_mm: float = 100.0,
               target_faces: int | None = None) -> Path:
    exports = output_dir / "exports"
    exports.mkdir(exist_ok=True)
    tf = target_faces or 0

    if fmt == "glb":
        return output_dir / "model.glb"

    if fmt in ("stl", "3mf", "step"):
        if fmt == "step" and not tf:
            tf = STEP_DEFAULT_MAX_FACES  # keep faceted B-rep tractable
        dst = exports / f"model_{int(size_mm)}mm_f{tf}.{fmt}"
        if dst.exists():
            return dst
        mesh = _scaled_for_print(_load_geometry(output_dir), size_mm,
                                 tf or None)
        if fmt == "stl":
            mesh.export(dst)  # binary STL
        elif fmt == "3mf":
            write_3mf(dst, mesh.vertices, mesh.faces)
        else:
            write_step(dst, mesh)
        _write_validation_sidecar(dst, mesh)
        return dst

    if fmt == "obj":
        loaded = trimesh.load(output_dir / "model.glb")
        scene = loaded if isinstance(loaded, trimesh.Scene) else \
            trimesh.Scene(loaded)
        has_texture = any(
            getattr(getattr(g, "visual", None), "material", None) is not None
            for g in scene.geometry.values())

        if not has_texture:
            dst = exports / "model.obj"
            if not dst.exists():
                _load_geometry(output_dir).export(dst)
            return dst

        # Textured OBJ -> obj + mtl + texture images, zipped together.
        dst = exports / "model_obj.zip"
        if dst.exists():
            return dst
        staging = exports / "obj_staging"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        scene.export(staging / "model.obj")
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(staging.iterdir()):
                zf.write(f, f.name)
        shutil.rmtree(staging)
        return dst

    raise ValueError(f"Unsupported export format: {fmt}")
