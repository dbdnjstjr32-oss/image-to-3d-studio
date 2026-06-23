"""Central configuration. Everything overridable via I23D_* environment vars."""

import os
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SERVER_DIR.parent


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value) if value else default


class Settings:
    host: str = os.environ.get("I23D_HOST", "127.0.0.1")
    port: int = int(os.environ.get("I23D_PORT", "8420"))

    data_dir: Path = _env_path("I23D_DATA_DIR", ROOT_DIR / "data")
    models_config: Path = _env_path("I23D_MODELS_CONFIG", SERVER_DIR / "models.yaml")

    # Per-image upload cap (MB) and max images per job.
    max_upload_mb: int = int(os.environ.get("I23D_MAX_UPLOAD_MB", "50"))
    max_images: int = int(os.environ.get("I23D_MAX_IMAGES", "32"))

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def weights_dir(self) -> Path:
        return self.data_dir / "weights"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jobs.sqlite3"

    def ensure_dirs(self) -> None:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.weights_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
