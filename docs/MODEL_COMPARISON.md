# Open-Source Image-to-3D Model Evaluation (June 2026)

This document records the evaluation that drove the model stack selection,
so it can be revisited as the field moves.

## Candidates considered

| Model | Org | License | Multi-image input | Texture output | Min VRAM | Status |
|---|---|---|---|---|---|---|
| **TRELLIS.2-4B** | Microsoft | **MIT** | ✅ up to ~16 views | ✅ PBR (basecolor/rough/metal/alpha) | ~24 GB (16 GB fp16/low-res) | **Selected — primary** |
| **Hunyuan3D-2.1** | Tencent | Hunyuan Community¹ | ❌ (single image) | ✅ PBR, best-in-class painting | 10 GB shape / 21 GB paint | **Selected — texture specialist** |
| **Hunyuan3D-2mv** | Tencent | Hunyuan Community¹ | ✅ labeled F/B/L/R views | ✅ via Hunyuan paint | ~12 GB | **Selected — labeled multi-view** |
| **TripoSG** | VAST AI | MIT | ❌ | ❌ shape only | 8–12 GB | **Selected — low-VRAM fallback** |
| TRELLIS (v1) | Microsoft | MIT | ✅ (experimental) | ✅ | 16 GB | Superseded by TRELLIS.2 |
| Hi3DGen | — | open | ❌ | ❌ (normal-bridged geometry) | ~12 GB | Strong geometry; no integrated texture; niche |
| Stable Fast 3D / SPAR3D | Stability AI | Community² | ❌ | ✅ basic | 6–8 GB | Speed-optimized; quality below requirement |
| TripoSR | Tripo/Stability | MIT | ❌ | ✅ basic | 6 GB | 2024-era quality; superseded |
| InstantMesh / Era3D / Unique3D | various | Apache/MIT | via MV diffusion | partial | 12–16 GB | Superseded by the above |

¹ Tencent Hunyuan Community License: open weights + training code, but
territorial restrictions (at time of writing the license text excludes the
EU, UK and South Korea) and use conditions. **Verify against your
jurisdiction and use case before enabling these adapters.**
² Stability community license: free under a revenue threshold.

## Why TRELLIS.2 as primary

- **Quality**: community head-to-head evaluations through 2026 consistently
  rank TRELLIS.2 first overall (one published comparison: preferred in 68%
  of cases, with Hunyuan3D second at 24%). Its O-Voxel sparse representation
  generates at up to 1536³ effective resolution and decodes to a clean,
  remeshed, PBR-textured GLB in a single pipeline.
- **Multi-image**: it accepts multiple views of the same object as
  conditioning (the requirement driving this project). Practical guidance
  from upstream issues: 2–4 well-separated, consistently-lit views help;
  inconsistent view sets can *hurt* — the UI therefore lets you run
  single-image too.
- **License**: MIT — no territorial or commercial limits, weights included.
- **Cost of admission**: Linux-only custom CUDA ops and ~24 GB VRAM is the
  main drawback; the Docker image and a 16 GB fp16 path mitigate it.

## Why the others stay in the stack

- **Hunyuan3D-2.1** still produces the most refined PBR texture painting at
  maximum settings and is fully open (weights *and* training code). It is
  the "hero asset" backend when license territory permits.
- **Hunyuan3D-2mv** is the only selected model that consumes *labeled*
  orthogonal views (front/back/left/right), which beats unlabeled
  conditioning when you can photograph the object deliberately.
- **TripoSG** (MIT) covers 8–12 GB consumer GPUs with excellent geometry,
  at the cost of textures.

## Pipeline implication

Quality-first flow used by this service:

```
photos → rembg matting → multi-view-capable generator (TRELLIS.2 / 2mv)
       → PBR textured GLB → cleanup (dust removal, hole fill, optional decimate)
       → preview GLB + print-ready STL/3MF + OBJ
```

## Re-evaluation triggers

Swap or add adapters (see `docs/ARCHITECTURE.md`, ~1 file + 1 yaml entry) when:
- Hunyuan3D-2.5+ or PolyGen weights are open-sourced (tracked in upstream
  issue #111 of the 2.1 repo),
- a TRELLIS.2 successor or a strong multi-view-native model lands,
- sparse-voxel models (Direct3D-S2 line) publish open weights at quality
  parity with lower VRAM.

## Sources

- [microsoft/TRELLIS.2](https://github.com/microsoft/TRELLIS.2) · [TRELLIS.2-4B weights](https://huggingface.co/microsoft/TRELLIS.2-4B) · [project page](https://microsoft.github.io/TRELLIS.2/)
- [Tencent-Hunyuan/Hunyuan3D-2.1](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1) · [paper](https://arxiv.org/html/2506.15442v1) · [2.5 open-source inquiry](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1/issues/111)
- [Tencent-Hunyuan/Hunyuan3D-2 (2mv)](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) · [MV release note](https://www.pixelsham.com/2025/06/14/tencent-hunyuan3d-2-0-adds-mv-multi-view-and-mv-mini/)
- [VAST-AI-Research/TripoSG](https://github.com/VAST-AI-Research/TripoSG)
- Comparisons: [HuggingFace image-to-3D roundup 2026](https://trellis2.app/blog/best-image-to-3d-models-huggingface) · [Pixal3D vs Trellis 2 vs Hunyuan 3D](https://www.3daistudio.com/blog/pixal3d-vs-trellis-2-vs-hunyuan-3d-comparison) · [open 3D-gen APIs 2026](https://www.pixazo.ai/blog/best-open-source-3d-model-generation-apis) · [TRELLIS.2 multi-image issues #10/#77/#103](https://github.com/microsoft/TRELLIS.2/issues/103)
- VRAM/deployment: [TRELLIS.2 open-source debut analysis](https://www.communeify.com/en/blog/microsoft-trellis-2-opensource-4b-parameter-image-to-3d-model/) · [TRELLIS-BOX fp16 fork](https://github.com/off-by-some/TRELLIS-BOX)
