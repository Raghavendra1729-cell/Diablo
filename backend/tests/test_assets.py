"""The built UI files are cached for good; a missing one never is."""

import importlib.util
import os

from fastapi import FastAPI
from fastapi.testclient import TestClient

import main
from src.api.assets import BuiltAssets


def test_built_files_are_cached_and_a_missing_file_is_not(tmp_path):
    (tmp_path / "index-abc.js").write_text("1")
    app = FastAPI()
    app.mount("/assets", BuiltAssets(directory=tmp_path))
    client = TestClient(app)
    found = client.get("/assets/index-abc.js")
    assert found.status_code == 200
    assert found.headers["cache-control"] == "public, max-age=31536000, immutable"
    again = client.get("/assets/index-abc.js", headers={"If-None-Match": found.headers["etag"]})
    assert again.status_code == 304
    missing = client.get("/assets/index-old.js")
    assert missing.status_code == 404
    assert "cache-control" not in missing.headers


def test_a_link_checker_that_sends_head_gets_the_page(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html></html>")
    real = os.path.isdir
    monkeypatch.setattr(os.path, "isdir", lambda p: os.path.join("chat-ui", "dist") in str(p) or real(p))
    spec = importlib.util.spec_from_file_location("main_with_ui", main.__file__)
    built = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(built)
    monkeypatch.setattr(built, "frontend_dist", str(tmp_path))
    client = TestClient(built.app)
    assert client.head("/").status_code == 200
    assert client.head("/v1/nope").status_code == 404
