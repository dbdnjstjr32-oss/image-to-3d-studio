"""GPU detection without importing torch into the server process.

Uses nvidia-smi so the lightweight control plane never needs CUDA libraries.
"""

import shutil
import subprocess


def gpu_info() -> dict:
    info: dict = {"cuda_available": False, "gpus": []}
    smi = shutil.which("nvidia-smi")
    if not smi:
        return info
    try:
        out = subprocess.run(
            [smi, "--query-gpu=name,memory.total,memory.free,driver_version",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return info
        for line in out.stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 4:
                info["gpus"].append({
                    "name": parts[0],
                    "vram_total_mb": int(float(parts[1])),
                    "vram_free_mb": int(float(parts[2])),
                    "driver": parts[3],
                })
        info["cuda_available"] = bool(info["gpus"])
    except (subprocess.TimeoutExpired, ValueError, OSError):
        pass
    return info
