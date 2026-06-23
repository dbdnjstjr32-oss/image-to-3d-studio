"""Tencent Hunyuan3D-2mv adapter — labeled multi-view input (front/back/left/right).

Upstream: https://github.com/Tencent-Hunyuan/Hunyuan3D-2 (the 2.0 repo hosts
the multi-view checkpoint `tencent/Hunyuan3D-2mv`).

Best backend when you can photograph clean orthogonal views of the object.
Images are mapped to views via the job's view_tags; untagged images are
assigned in upload order: front, back, left, right.

Same Tencent Hunyuan community license caveat as Hunyuan3D-2.1.
"""

from pathlib import Path

from pipeline.params import GenerationParams

from .base import AdapterInfo, BaseAdapter, GenerationResult, ProgressFn

VIEW_ORDER = ("front", "back", "left", "right")


class Hunyuan3D2MVAdapter(BaseAdapter):
    INFO = AdapterInfo(
        id="hunyuan3d2mv",
        name="Hunyuan3D-2mv (multi-view)",
        description="Shape generation conditioned on labeled front/back/"
                    "left/right photos, plus Hunyuan texture painting. "
                    "Check license territory limits.",
        license="Tencent Hunyuan Community License",
        homepage="https://github.com/Tencent-Hunyuan/Hunyuan3D-2",
        multi_image=True,
        max_images=4,
        textured=False,
        min_vram_gb=8.0,
    )

    def _map_views(self, images: list[Path],
                   params: GenerationParams) -> dict:
        from PIL import Image
        tags = list(params.view_tags) + ["auto"] * (len(images) - len(params.view_tags))
        views: dict = {}
        remaining = [v for v in VIEW_ORDER]
        # Pass 1: explicit tags win.
        pending = []
        for img, tag in zip(images, tags):
            tag = (tag or "auto").lower()
            if tag in VIEW_ORDER and tag not in views:
                views[tag] = img
                remaining.remove(tag)
            else:
                pending.append(img)
        # Pass 2: untagged images fill remaining slots in canonical order.
        for img, slot in zip(pending, remaining):
            views[slot] = img
        return {k: Image.open(v).convert("RGBA") for k, v in views.items()}

    def generate(self, images: list[Path], workdir: Path,
                 params: GenerationParams,
                 progress: ProgressFn) -> GenerationResult:
        self._inject_repo()

        views = self._map_views(images, params)
        progress("generate", 0.08,
                 f"Loading Hunyuan3D-2mv (views: {', '.join(views)})")

        from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
        model_id = self.settings.get("shape_model_id", "tencent/Hunyuan3D-2mv")
        # `subfolder` selects checkpoint variants — e.g. the ~0.6B
        # 'hunyuan3d-dit-v2-mv-mini' that fits 8 GB GPUs.
        subfolder = self.settings.get("subfolder")
        if subfolder:
            try:
                pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
                    model_id, subfolder=subfolder)
            except TypeError:
                pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
                    model_id)
        else:
            pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
                model_id)

        seed = self._resolve_seed(params)
        steps = int(params.pick(self.settings.get("steps"), 50))
        progress("generate", 0.2, f"Generating shape ({steps} steps, seed {seed})")
        try:
            import torch
            generator = torch.Generator().manual_seed(seed)
            mesh = pipeline(image=views, num_inference_steps=steps,
                            generator=generator)[0]
        except TypeError:
            mesh = pipeline(image=views)[0]

        untextured = workdir / "hunyuan_mv_shape.glb"
        mesh.export(str(untextured))
        del pipeline
        import gc
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass

        if not params.texture:
            return GenerationResult(mesh_path=untextured, textured=False)

        progress("generate", 0.6, "Painting textures (Hunyuan3D-2 texgen)")
        import trimesh
        from hy3dgen.texgen import Hunyuan3DPaintPipeline
        paint = Hunyuan3DPaintPipeline.from_pretrained(
            self.settings.get("paint_model_id", "tencent/Hunyuan3D-2"))
        # Texture conditioning uses the front view (or the first image).
        from PIL import Image
        front = views.get("front") or next(iter(views.values()))
        textured_mesh = paint(trimesh.load(untextured), image=front)

        out = workdir / "hunyuan_mv_textured.glb"
        textured_mesh.export(str(out))
        return GenerationResult(mesh_path=out, textured=True)
