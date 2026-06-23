"""API tests: registry, validation, and a full mock-backend job lifecycle."""

import io
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("I23D_DATA_DIR", str(tmp_path / "data"))
    # Reload config-dependent modules so the temp data dir applies.
    for mod in list(sys.modules):
        if mod.startswith(("app", "adapters", "pipeline")):
            del sys.modules[mod]
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


def _png_bytes() -> bytes:
    from PIL import Image

    img = Image.radial_gradient("L").resize((64, 64))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert "gpu" in body


def test_models_lists_mock(client):
    models = client.get("/api/models").json()
    ids = {m["id"] for m in models}
    assert "mock" in ids
    mock = next(m for m in models if m["id"] == "mock")
    assert mock["available"] is True


def test_create_job_validation(client):
    r = client.post("/api/jobs", data={"model_id": "nope"},
                    files=[("images", ("a.png", _png_bytes(), "image/png"))])
    assert r.status_code == 404

    r = client.post("/api/jobs", data={"model_id": "mock"},
                    files=[("images", ("a.gif", b"GIF89a", "image/gif"))])
    assert r.status_code == 422

    r = client.post("/api/jobs", data={"model_id": "mock", "params": "{bad"},
                    files=[("images", ("a.png", _png_bytes(), "image/png"))])
    assert r.status_code == 422


def test_mock_job_end_to_end(client):
    r = client.post(
        "/api/jobs",
        data={"model_id": "mock",
              "params": '{"quality":"draft","remove_background":false}'},
        files=[("images", ("a.png", _png_bytes(), "image/png")),
               ("images", ("b.png", _png_bytes(), "image/png"))],
    )
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]

    deadline = time.time() + 120
    status = None
    while time.time() < deadline:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] in ("completed", "failed"):
            break
        time.sleep(1)
    assert status and status["status"] == "completed", \
        client.get(f"/api/jobs/{job_id}/log").text

    assert client.get(f"/api/jobs/{job_id}/preview.glb").status_code == 200

    v = client.get(f"/api/jobs/{job_id}/validation")
    assert v.status_code == 200
    assert "checks" in v.json()

    for fmt in ("stl", "3mf", "obj", "glb"):
        r = client.get(f"/api/jobs/{job_id}/export/{fmt}?size_mm=50")
        assert r.status_code == 200, f"{fmt}: {r.text}"
        assert len(r.content) > 100
    assert client.get(f"/api/jobs/{job_id}/export/stl?size_mm=50") \
        .headers.get("X-Mesh-Valid") in ("true", "false")

    # STEP: 200 if an OpenCascade binding is installed, else a clear 501.
    r = client.get(f"/api/jobs/{job_id}/export/step?size_mm=50")
    assert r.status_code in (200, 501), r.text
