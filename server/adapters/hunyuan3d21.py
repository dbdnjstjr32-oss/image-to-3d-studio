"""Tencent Hunyuan3D-2.1 adapter — strongest open PBR texture painting.

Upstream: https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1
Shape: Hunyuan3D-DiT flow-matching (~10 GB VRAM).
Texture: Hunyuan3D-Paint multi-view PBR synthesis (~21 GB VRAM).

Single-image conditioning (extra images are ignored with a warning — use the
hunyuan3d2mv adapter for true multi-view input).

LICENSE NOTE: weights ship under the Tencent Hunyuan community license, which
carries territorial restrictions (at time of writing: EU, UK, South Korea
excluded) and usage conditions. Review it before enabling commercially.
"""

import shutil
from pathlib import Path

from pipeline.params import GenerationParams

from .base import AdapterInfo, BaseAdapter, GenerationResult, ProgressFn


class Hunyuan3D21Adapter(BaseAdapter):
    INFO = AdapterInfo(
        id="hunyuan3d21",
        name="Hunyuan3D-2.1 (Tencent)",
        description="High-fidelity shape + production-grade PBR textures. "
                    "Single-image input. Check license territory limits.",
        license="Tencent Hunyuan Community License",
        homepage="https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1",
        multi_image=False,
        max_images=1,
        textured=True,
        min_vram_gb=10.0,
    )

    def generate(self, images: list[Path], workdir: Path,
                 params: GenerationParams,
                 progress: ProgressFn) -> GenerationResult:
        repo = self._inject_repo()
        # Hunyuan3D-2.1 packages its two stages as sibling top-level dirs.
        import sys
        for sub in ("hy3dshape", "hy3dpaint"):
            p = str(repo / sub)
            if p not in sys.path:
                sys.path.insert(0, p)

        from PIL import Image

        if len(images) > 1:
            progress("generate", 0.05,
                     "Hunyuan3D-2.1 is single-image - using the first image")

        progress("generate", 0.08, "Loading Hunyuan3D-DiT shape pipeline")
        from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline
        shape_pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
            self.settings.get("shape_model_id", "tencent/Hunyuan3D-2.1"))

        image = Image.open(images[0]).convert("RGBA")
        seed = self._resolve_seed(params)
        steps = int(params.pick(self.settings.get("steps"), 50))

        progress("generate", 0.2, f"Generating shape ({steps} steps, seed {seed})")
        mesh = self._run_shape(shape_pipeline, image, steps, seed)

        untextured = workdir / "hunyuan_shape.glb"
        mesh.export(str(untextured))
        del shape_pipeline, mesh
        self._free_vram()

        if not params.texture:
            return GenerationResult(mesh_path=untextured, textured=False)

        progress("generate", 0.55, "Painting PBR textures (Hunyuan3D-Paint)")
        textured = self._paint(untextured, images[0], workdir, params)
        return GenerationResult(mesh_path=textured, textured=True)

    # ------------------------------------------------- integration surface
    def _run_shape(self, pipeline, image, steps: int, seed: int):
        try:
            import torch
            generator = torch.Generator().manual_seed(seed)
            return pipeline(image=image, num_inference_steps=steps,
                            generator=generator)[0]
        except TypeError:
            return pipeline(image=image)[0]

    def _paint(self, mesh_path: Path, image_path: Path, workdir: Path,
               params: GenerationParams) -> Path:
        from textureGenPipeline import (Hunyuan3DPaintConfig,
                                        Hunyuan3DPaintPipeline)

        max_views = int(params.pick(self.settings.get("paint_max_num_view"), 6))
        resolution = int(params.pick(self.settings.get("paint_resolution"), 512))
        paint = Hunyuan3DPaintPipeline(
            Hunyuan3DPaintConfig(max_num_view=max_views, resolution=resolution))
        result = paint(str(mesh_path), image_path=str(image_path))

        out = workdir / "hunyuan_textured.glb"
        result_path = Path(result) if isinstance(result, (str, Path)) else None
        if result_path and result_path.exists():
            if result_path.resolve() != out.resolve():
                shutil.copyfile(result_path, out)
        else:  # pipeline returned a mesh object
            result.export(str(out))
        return out

    @staticmethod
    def _free_vram() -> None:
        import gc
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
