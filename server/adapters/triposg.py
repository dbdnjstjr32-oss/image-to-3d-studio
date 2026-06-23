"""VAST-AI TripoSG adapter — high-fidelity geometry on modest VRAM (MIT).

Upstream: https://github.com/VAST-AI-Research/TripoSG
Rectified-flow shape transformer, ~8-12 GB VRAM, no texture stage — pairs
well with smaller GPUs or when only printable geometry is needed.
"""

from pathlib import Path

from pipeline.params import GenerationParams

from .base import AdapterInfo, BaseAdapter, GenerationResult, ProgressFn


class TripoSGAdapter(BaseAdapter):
    INFO = AdapterInfo(
        id="triposg",
        name="TripoSG (VAST AI)",
        description="High-fidelity shape generation on ~8-12 GB VRAM. "
                    "Geometry only (no textures). MIT licensed.",
        license="MIT",
        homepage="https://github.com/VAST-AI-Research/TripoSG",
        multi_image=False,
        max_images=1,
        textured=False,
        min_vram_gb=8.0,
    )

    def generate(self, images: list[Path], workdir: Path,
                 params: GenerationParams,
                 progress: ProgressFn) -> GenerationResult:
        self._inject_repo()

        import numpy as np
        import torch
        import trimesh

        from triposg.pipelines.pipeline_triposg import TripoSGPipeline
        from huggingface_hub import snapshot_download
        device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if device == "cuda" else torch.float32
        model_id = self.settings.get("model_id", "VAST-AI/TripoSG")
        
        progress("generate", 0.08, f"Downloading {model_id} weights")
        weights_dir = snapshot_download(repo_id=model_id)
        
        progress("generate", 0.15, "Loading TripoSG pipeline")
        pipe = TripoSGPipeline.from_pretrained(weights_dir).to(device, dtype)

        seed = self._resolve_seed(params)
        steps = int(params.pick(self.settings.get("steps"), 50))
        guidance = float(self.settings.get("guidance_scale", 7.0))

        progress("generate", 0.25, f"Sampling ({steps} steps, seed {seed})")
        from PIL import Image
        input_image = Image.open(images[0]).convert("RGB")
        outputs = pipe(
            image=input_image,
            generator=torch.Generator(device=device).manual_seed(seed),
            num_inference_steps=steps,
            guidance_scale=guidance,
            use_flash_decoder=False,
        ).samples[0]

        progress("generate", 0.8, "Building mesh")
        mesh = trimesh.Trimesh(
            vertices=np.asarray(outputs[0], dtype=np.float64),
            faces=np.ascontiguousarray(outputs[1]))
        out = workdir / "triposg.ply"
        mesh.export(out)
        return GenerationResult(mesh_path=out, textured=False)
