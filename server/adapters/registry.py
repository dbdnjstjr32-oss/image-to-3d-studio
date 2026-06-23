"""Loads models.yaml and instantiates adapters on demand.

Adapter modules are imported eagerly for metadata only — by convention they
contain no heavy imports at module level (see base.py), so this is cheap and
safe in the server process.
"""

import importlib
from pathlib import Path

import yaml

from .base import BaseAdapter


class Registry:
    def __init__(self, config_path: Path) -> None:
        self.config_path = Path(config_path)
        self.root_dir = self.config_path.resolve().parents[1]
        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8"))
        self._entries: dict[str, dict] = {}
        for entry in raw.get("adapters", []):
            if not entry.get("enabled", True):
                continue
            self._entries[entry["id"]] = entry

    # ----------------------------------------------------------- internals
    def _adapter_class(self, entry: dict) -> type[BaseAdapter]:
        module_name, _, class_name = entry["class"].partition(":")
        module = importlib.import_module(module_name)
        return getattr(module, class_name)

    def _instantiate(self, entry: dict) -> BaseAdapter:
        cls = self._adapter_class(entry)
        return cls(settings=entry.get("settings") or {},
                   root_dir=self.root_dir)

    # ------------------------------------------------------------- public
    def get(self, model_id: str) -> dict | None:
        entry = self._entries.get(model_id)
        if entry is None:
            return None
        return next(m for m in self.list_models() if m["id"] == model_id)

    def list_models(self) -> list[dict]:
        models = []
        for entry in self._entries.values():
            adapter = self._instantiate(entry)
            info = adapter.INFO
            ok, reason = adapter.available()
            models.append({
                "id": info.id,
                "name": info.name,
                "description": info.description,
                "license": info.license,
                "homepage": info.homepage,
                "multi_image": info.multi_image,
                "max_images": info.max_images,
                "textured": info.textured,
                "min_vram_gb": info.min_vram_gb,
                "default": bool(entry.get("default", False)),
                "available": ok,
                "unavailable_reason": reason,
            })
        return models

    def create_adapter(self, model_id: str) -> BaseAdapter:
        entry = self._entries.get(model_id)
        if entry is None:
            raise KeyError(f"Unknown model '{model_id}'")
        return self._instantiate(entry)

    def python_for(self, model_id: str) -> str | None:
        entry = self._entries.get(model_id) or {}
        return entry.get("python") or None
