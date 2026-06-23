"""Dependency-free generation parameters shared by worker and adapters.

(The FastAPI layer validates the same shape with pydantic in app/schemas.py;
this mirror exists so worker environments don't need pydantic/fastapi.)
"""

from dataclasses import dataclass, field


@dataclass
class GenerationParams:
    seed: int = 0                  # 0 = pick a random seed
    quality: str = "max"           # draft | standard | max
    texture: bool = True
    remove_background: bool = True
    align_images: bool = True      # silhouette crop/center/scale normalization
    repair: bool = True            # watertight repair (pymeshfix ladder)
    remesh: str = "off"            # off | isotropic
    target_faces: int = 0          # 0 = keep native density
    max_condition_views: int = 0   # 0 = adapter default (view auto-selection)
    view_tags: list = field(default_factory=list)
    adapter_overrides: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "GenerationParams":
        known = {f for f in cls.__dataclass_fields__}  # noqa: C416
        return cls(**{k: v for k, v in d.items() if k in known})

    def pick(self, table: object, default=None):
        """Resolve a models.yaml per-quality setting.

        Accepts either a plain value or a {draft:..., standard:..., max:...}
        mapping and returns the value for the current quality preset.
        """
        if isinstance(table, dict):
            return table.get(self.quality, table.get("max", default))
        return table if table is not None else default
