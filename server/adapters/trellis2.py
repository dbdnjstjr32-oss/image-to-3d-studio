"""Microsoft TRELLIS.2 (4B) adapter — primary quality backend.

Upstream: https://github.com/microsoft/TRELLIS.2 (MIT).
Install via scripts/install.sh --trellis2 or the Docker image; needs Linux /
WSL2 and ~24 GB VRAM (16 GB is workable at lower resolutions with fp16).

Multi-image: TRELLIS.2 conditions on a list of views of the same object
(community guidance: 1-4 well-separated views work best; a single clean image
can beat poorly matched multi-view sets).

If a future TRELLIS release changes the pipeline API, the integration surface
is only `_run_pipeline()` and `_to_glb()` below.
"""

import os
from pathlib import Path

from pipeline.params import GenerationParams

from .base import AdapterInfo, BaseAdapter, GenerationResult, ProgressFn


class Trellis2Adapter(BaseAdapter):
    INFO = AdapterInfo(
        id="trellis2",
        name="TRELLIS.2-4B (Microsoft)",
        description="State-of-the-art image-to-3D (mid-2026). O-Voxel sparse "
                    "representation up to 1536^3, PBR-textured GLB output, "
                    "multi-image conditioning.",
        license="MIT",
        homepage="https://github.com/microsoft/TRELLIS.2",
        multi_image=True,
        max_images=32,
        textured=True,
        min_vram_gb=16.0,
    )

    def generate(self, images: list[Path], workdir: Path,
                 params: GenerationParams,
                 progress: ProgressFn) -> GenerationResult:
        os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
        os.environ.setdefault("ATTN_BACKEND",
                              self.settings.get("attn_backend", "flash-attn"))
        self._inject_repo()

        from PIL import Image

        progress("generate", 0.08, "Loading TRELLIS.2 pipeline (4B weights)")
        from trellis2.pipelines import Trellis2ImageTo3DPipeline
        pipeline = Trellis2ImageTo3DPipeline.from_pretrained(
            self.settings.get("model_id", "microsoft/TRELLIS.2-4B"))
        pipeline.cuda()

        # 8-32 uploads are welcome, but conditioning works best on a small
        # diverse subset — pick the k most visually distinct views.
        k = params.max_condition_views or \
            int(self.settings.get("max_condition_views", 8))
        if len(images) > k:
            from pipeline.preprocess import select_diverse_views
            images = select_diverse_views(images, k)
            progress("generate", 0.06,
                     f"Selected {len(images)} diverse views for conditioning")

        pil_images = [Image.open(p) for p in images]
        seed = self._resolve_seed(params)
        resolution = int(params.pick(self.settings.get("resolution"), 1024))

        progress("generate", 0.25,
                 f"Sampling structured latents ({resolution}^3, seed {seed}, "
                 f"{len(pil_images)} view(s))")
        mesh = self._run_pipeline(pipeline, pil_images, seed, resolution)

        progress("generate", 0.7, "Decoding O-Voxel to textured mesh")
        out = workdir / "trellis2.glb"
        self._to_glb(mesh, out, params)
        return GenerationResult(mesh_path=out, textured=True)

    # ------------------------------------------------- integration surface
    def _run_pipeline(self, pipeline, pil_images, seed: int, resolution: int):
        """Single call into upstream; isolates us from API drift."""
        run_kwargs = dict(self.settings.get("run_kwargs", {}))
        run_kwargs.setdefault("seed", seed)
        if resolution:
            run_kwargs.setdefault("resolution", resolution)

        condition = pil_images if len(pil_images) > 1 else pil_images[0]
        try:
            return pipeline.run(condition, **run_kwargs)[0]
        except TypeError:
            # Older signature: no resolution kwarg / no multi-image list.
            run_kwargs.pop("resolution", None)
            return pipeline.run(pil_images[0], **run_kwargs)[0]

    def _to_glb(self, mesh, out: Path, params: GenerationParams) -> None:
        import o_voxel

        decimation = int(params.pick(
            self.settings.get("decimation_target"), 1_000_000))
        tex_size = int(params.pick(self.settings.get("texture_size"), 4096))
        glb = o_voxel.postprocess.to_glb(
            vertices=mesh.vertices, faces=mesh.faces,
            attr_volume=mesh.attrs, coords=mesh.coords,
            attr_layout=mesh.layout, voxel_size=mesh.voxel_size,
            aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]],
            decimation_target=decimation, texture_size=tex_size,
            remesh=True, remesh_band=1, remesh_project=0,
        )
        glb.export(str(out))
