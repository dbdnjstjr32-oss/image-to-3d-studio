"""Application entry point: `python -m app.main` (run from server/)."""

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

# Allow `adapters` / `pipeline` / `worker` imports when launched from server/.
SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from adapters.registry import Registry  # noqa: E402

from . import db  # noqa: E402
from .config import settings  # noqa: E402
from .jobqueue import JobRunner  # noqa: E402
from .routes import router  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    db.init_db()
    app.state.registry = Registry(settings.models_config)
    app.state.runner = JobRunner(app.state.registry)
    app.state.runner.start()
    yield
    app.state.runner.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="Image-to-3D Studio", version="1.0.0", lifespan=lifespan)
    app.include_router(router)
    app.mount("/", StaticFiles(directory=SERVER_DIR / "webui", html=True),
              name="webui")
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port,
                log_level="info")
