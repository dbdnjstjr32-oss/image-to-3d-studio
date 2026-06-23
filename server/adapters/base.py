"""Adapter contract — the only interface a model integration must satisfy.

RULES FOR ADAPTER AUTHORS
  1. Keep ALL heavy imports (torch, the model repo, diffusers...) inside
     methods, never at module top level. The server imports adapter modules
     only to read INFO/metadata and must stay lightweight.
  2. `generate()` runs inside a dedicated worker subprocess: it may allocate
     the whole GPU, load weights lazily, and not bother freeing them — the
     process exits after the job.
  3. Return the best-quality artifact you have: a textured GLB if the model
     produces textures, otherwise any trimesh-loadable mesh (ply/obj/glb).
     The shared postprocess/export pipeline handles the rest.
  4. `available()` should be a cheap filesystem/import check used to tell
     the UI whether the backend is installed.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pipeline.params import GenerationParams

# progress(stage, fraction_0_to_1, message)
ProgressFn = Callable[[str, float, str], None]


@dataclass(frozen=True)
class AdapterInfo:
    id: str
    name: str
    description: str
    license: str
    homepage: str
    multi_image: bool
    max_images: int
    textured: bool
    min_vram_gb: float


@dataclass
class GenerationResult:
    mesh_path: Path          # textured GLB preferred, any mesh format accepted
    textured: bool
    extras: dict = field(default_factory=dict)


class BaseAdapter(ABC):
    INFO: AdapterInfo

    def __init__(self, settings: dict | None = None,
                 root_dir: Path | None = None) -> None:
        self.settings = settings or {}
        # Repository root, for resolving relative paths like third_party/...
        self.root_dir = root_dir or Path(__file__).resolve().parents[2]

    def resolve(self, relative: str) -> Path:
        p = Path(relative)
        return p if p.is_absolute() else self.root_dir / p

    def available(self) -> tuple[bool, str]:
        """(is_installed, reason_if_not). Default: repo_dir must exist."""
        repo = self.settings.get("repo_dir")
        if repo and not self.resolve(repo).exists():
            return False, (f"Model repository not found at '{repo}'. "
                           "Run the install script for this adapter.")
        return True, ""

    @abstractmethod
    def generate(self, images: list[Path], workdir: Path,
                 params: GenerationParams,
                 progress: ProgressFn) -> GenerationResult:
        ...

    # ------------------------------------------------------------- helpers
    def _inject_repo(self) -> Path:
        """Put the cloned upstream repo on sys.path (call inside generate)."""
        import sys
        repo = self.resolve(self.settings["repo_dir"])
        if str(repo) not in sys.path:
            sys.path.insert(0, str(repo))
        return repo

    @staticmethod
    def _resolve_seed(params: GenerationParams) -> int:
        if params.seed:
            return params.seed
        import random
        return random.randint(1, 2**31 - 1)
