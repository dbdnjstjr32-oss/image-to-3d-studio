#!/usr/bin/env python3
"""Pre-download model weights into the project's Hugging Face cache.

All adapters also download weights automatically on first use; this script
just lets you front-load the (large) downloads and run offline afterwards.

Usage:
    python scripts/download_weights.py --model trellis2
    python scripts/download_weights.py --model hunyuan3d21 --model triposg
    python scripts/download_weights.py --all
"""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REPOS = {
    "trellis2": ["microsoft/TRELLIS.2-4B"],
    "hunyuan3d21": ["tencent/Hunyuan3D-2.1"],
    "hunyuan3d2mv": ["tencent/Hunyuan3D-2mv", "tencent/Hunyuan3D-2"],
    "triposg": ["VAST-AI/TripoSG"],
    "rembg": [],  # handled separately below
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", choices=sorted(REPOS),
                        default=[], help="adapter id (repeatable)")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    targets = sorted(REPOS) if args.all else args.model
    if not targets:
        parser.error("Pass --model <id> (repeatable) or --all")

    os.environ.setdefault("HF_HOME", str(ROOT / "data" / "weights" / "hf"))
    from huggingface_hub import snapshot_download

    for target in targets:
        if target == "rembg":
            print(">> warming rembg matting model")
            try:
                from rembg import new_session
                new_session("birefnet-general")
            except Exception as exc:  # noqa: BLE001
                print(f"   rembg warmup skipped: {exc}")
            continue
        for repo in REPOS[target]:
            print(f">> downloading {repo} (this can be tens of GB)")
            path = snapshot_download(repo)
            print(f"   -> {path}")

    print("\nDone. Weights live under", os.environ["HF_HOME"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
