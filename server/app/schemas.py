"""API request/response models (the worker has its own dependency-free copy
of GenerationParams in pipeline.params to stay importable without FastAPI)."""

from typing import Optional

from pydantic import BaseModel, Field


class GenerationParamsIn(BaseModel):
    """User-facing generation options; validated then passed to the worker."""
    seed: int = Field(default=0, ge=0, description="0 = random seed")
    quality: str = Field(default="max", pattern="^(draft|standard|max)$")
    texture: bool = True
    remove_background: bool = True
    align_images: bool = Field(default=True,
                               description="silhouette crop/center/scale "
                                           "normalization across views")
    repair: bool = Field(default=True,
                         description="watertight repair before export")
    remesh: str = Field(default="off", pattern="^(off|isotropic)$")
    target_faces: int = Field(default=0, ge=0,
                              description="0 = keep adapter's native density")
    max_condition_views: int = Field(default=0, ge=0, le=16,
                                     description="0 = adapter default; cap "
                                                 "on views used for "
                                                 "conditioning (diverse "
                                                 "subset auto-selected)")
    view_tags: list[str] = Field(
        default_factory=list,
        description="Per-image view hint: auto|front|back|left|right",
    )
    adapter_overrides: dict = Field(default_factory=dict)


class JobOut(BaseModel):
    id: str
    model_id: str
    status: str
    stage: str = ""
    progress: float = 0.0
    message: str = ""
    error: str = ""
    images: list[str] = []
    params: dict = {}
    created_at: float
    started_at: Optional[float] = None
    finished_at: Optional[float] = None


class ModelOut(BaseModel):
    id: str
    name: str
    description: str
    license: str
    homepage: str
    multi_image: bool
    max_images: int
    textured: bool
    min_vram_gb: float
    default: bool = False
    available: bool = True
    unavailable_reason: str = ""
