"""CPU-only test adapter: builds a relief mesh from the first input image.

Exists so the entire upload -> queue -> worker -> postprocess -> export chain
can be verified on any machine in seconds, with no GPU and no model weights.
"""

import time
from pathlib import Path

from pipeline.params import GenerationParams

from .base import AdapterInfo, BaseAdapter, GenerationResult, ProgressFn

GRID = 96  # relief resolution (GRID x GRID heightfield)


class MockAdapter(BaseAdapter):
    INFO = AdapterInfo(
        id="mock",
        name="Mock (relief test)",
        description="CPU test backend - extrudes a relief from the first "
                    "image. For verifying the install, not for real use.",
        license="MIT (this project)",
        homepage="",
        multi_image=True,
        max_images=32,
        textured=False,
        min_vram_gb=0.0,
    )

    def available(self) -> tuple[bool, str]:
        return True, ""

    def generate(self, images: list[Path], workdir: Path,
                 params: GenerationParams,
                 progress: ProgressFn) -> GenerationResult:
        import numpy as np
        import trimesh
        from PIL import Image

        progress("generate", 0.1, "Building relief heightfield")
        img = Image.open(images[0]).convert("L").resize((GRID, GRID),
                                                        Image.LANCZOS)
        height = np.asarray(img, dtype=np.float64) / 255.0 * 0.25

        # Vertex grid: top surface (relief) + flat bottom, stitched watertight.
        xs = np.linspace(-0.5, 0.5, GRID)
        ys = np.linspace(-0.5, 0.5, GRID)
        xv, yv = np.meshgrid(xs, ys)
        top = np.stack([xv, -yv, height], axis=-1).reshape(-1, 3)
        bottom = top.copy()
        bottom[:, 2] = 0.0

        def quad_faces(offset: int, flip: bool) -> list:
            faces = []
            for r in range(GRID - 1):
                for c in range(GRID - 1):
                    a = offset + r * GRID + c
                    b, c2, d = a + 1, a + GRID, a + GRID + 1
                    if flip:
                        faces += [[a, c2, b], [b, c2, d]]
                    else:
                        faces += [[a, b, c2], [b, d, c2]]
            return faces

        progress("generate", 0.5, "Triangulating")
        n = GRID * GRID
        faces = quad_faces(0, flip=False) + quad_faces(n, flip=True)
        # Side walls connecting top edge ring to bottom edge ring.
        edge = ([i for i in range(GRID)] +
                [GRID - 1 + r * GRID for r in range(1, GRID)] +
                [n - 1 - i for i in range(1, GRID)] +
                [(GRID - 1 - r) * GRID for r in range(1, GRID - 1)])
        for i in range(len(edge)):
            t1, t2 = edge[i], edge[(i + 1) % len(edge)]
            faces += [[t1, t2, n + t1], [t2, n + t2, n + t1]]

        mesh = trimesh.Trimesh(
            vertices=np.vstack([top, bottom]), faces=faces, process=True)

        time.sleep(0.5)  # let the UI show a running state
        progress("generate", 0.85, "Exporting mesh")
        out = workdir / "mock_relief.ply"
        mesh.export(out)
        return GenerationResult(mesh_path=out, textured=False)
