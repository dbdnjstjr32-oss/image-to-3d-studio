"""Input image preparation: EXIF orientation, background removal, alignment,
and diverse-view selection. Produces RGBA PNGs the adapters consume directly.

Alignment (best-effort, silhouette-based): after matting, each image is
cropped to the object's alpha bounding box, then re-centered and re-scaled so
the object occupies the same fraction of a square canvas in every view. This
gives multi-view models consistent framing regardless of how the photos were
taken. Cross-view *pose* registration is the generator's job — these models
condition on unposed views by design.

Background removal uses rembg (BiRefNet-general when available, u2net
otherwise). If rembg is missing we log a warning and pass images through —
most adapters run their own internal matting as a fallback.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

CANVAS_SIDE = 1024       # output canvas (square)
OBJECT_FRACTION = 0.80   # object's longest side relative to canvas
ALPHA_THRESHOLD = 10     # alpha > this counts as "object"

_session = None


def _rembg_session():
    global _session  # noqa: PLW0603 — model load is expensive, cache it
    if _session is None:
        from rembg import new_session
        try:
            _session = new_session("birefnet-general")
        except Exception:  # noqa: BLE001 — model download can fail offline
            _session = new_session("u2net")
    return _session


def _alpha_bbox(img: Image.Image) -> tuple[int, int, int, int] | None:
    alpha = np.asarray(img.getchannel("A"))
    rows = np.any(alpha > ALPHA_THRESHOLD, axis=1)
    cols = np.any(alpha > ALPHA_THRESHOLD, axis=0)
    if not rows.any() or not cols.any():
        return None
    y0, y1 = np.argmax(rows), len(rows) - np.argmax(rows[::-1])
    x0, x1 = np.argmax(cols), len(cols) - np.argmax(cols[::-1])
    return int(x0), int(y0), int(x1), int(y1)


def _align_to_canvas(img: Image.Image) -> Image.Image:
    """Crop to the object, center it, normalize its on-canvas scale."""
    bbox = _alpha_bbox(img)
    if bbox is not None:
        img = img.crop(bbox)
    target = int(CANVAS_SIDE * OBJECT_FRACTION)
    scale = target / max(img.size)
    img = img.resize((max(1, round(img.width * scale)),
                      max(1, round(img.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS_SIDE, CANVAS_SIDE), (0, 0, 0, 0))
    canvas.paste(img, ((CANVAS_SIDE - img.width) // 2,
                       (CANVAS_SIDE - img.height) // 2))
    return canvas


def _pad_square(img: Image.Image) -> Image.Image:
    side = max(img.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    if side > CANVAS_SIDE * 2:
        canvas = canvas.resize((CANVAS_SIDE * 2, CANVAS_SIDE * 2),
                               Image.LANCZOS)
    return canvas


def prepare_images(images: list[Path], out_dir: Path, *,
                   remove_background: bool, align: bool = True,
                   progress) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)

    remover = None
    if remove_background:
        try:
            from rembg import remove as rembg_remove
            remover = rembg_remove
        except ImportError:
            progress("preprocess", 0.0,
                     "rembg not installed - skipping background removal")

    results: list[Path] = []
    for i, src in enumerate(images):
        progress("preprocess", (i / max(len(images), 1)) * 0.05,
                 f"Image {i + 1}/{len(images)}")
        img = Image.open(src)
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGBA")

        already_matted = img.getextrema()[3][0] < 250  # has transparency
        if remover is not None and not already_matted:
            img = remover(img, session=_rembg_session())

        img = _align_to_canvas(img) if align else _pad_square(img)

        dst = out_dir / f"{i + 1:02d}.png"
        img.save(dst)
        results.append(dst)
    return results


# ----------------------------------------------------- view selection ----
def _dhash(img: Image.Image, size: int = 8) -> int:
    """Difference hash — cheap perceptual fingerprint, no extra deps."""
    g = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = np.asarray(g, dtype=np.int16)
    bits = (px[:, 1:] > px[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def select_diverse_views(images: list[Path], k: int) -> list[Path]:
    """Greedy max-min selection of k visually distinct views.

    With 8-32 photos of an object, near-duplicate angles add conditioning
    noise rather than information. We keep the first image (assumed the
    user's preferred/front view), then repeatedly add the image most
    different from everything already selected.
    """
    if k <= 0 or len(images) <= k:
        return list(images)
    hashes = [_dhash(Image.open(p)) for p in images]
    selected = [0]
    while len(selected) < k:
        best_idx, best_score = -1, -1
        for i in range(len(images)):
            if i in selected:
                continue
            score = min(_hamming(hashes[i], hashes[j]) for j in selected)
            if score > best_score:
                best_idx, best_score = i, score
        selected.append(best_idx)
    return [images[i] for i in sorted(selected)]
