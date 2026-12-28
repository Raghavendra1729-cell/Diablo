"""The built UI files are cached for good; a missing one never is."""

import importlib.util
import os
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

import main
from src.api.assets import BuiltAssets

CHAT_UI = Path(__file__).parent.parent.parent / "chat-ui"


def client_with_ui(dist: Path, monkeypatch) -> TestClient:
    """The app as it is in the image, where the built UI lies next to it."""
    real = os.path.isdir
    monkeypatch.setattr(os.path, "isdir", lambda p: os.path.join("chat-ui", "dist") in str(p) or real(p))
    spec = importlib.util.spec_from_file_location("main_with_ui", main.__file__)
    built = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(built)
    monkeypatch.setattr(built, "frontend_dist", str(dist))
    return TestClient(built.app)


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
    client = client_with_ui(tmp_path, monkeypatch)
    assert client.head("/").status_code == 200
    assert client.head("/v1/nope").status_code == 404


def test_a_link_preview_gets_the_picture_that_the_page_names(monkeypatch):
    page = (CHAT_UI / "index.html").read_text()
    named = dict(re.findall(r'<meta property="og:image(:?\w*)" content="([^"]+)"', page))
    path = re.sub("^https://[^/]+", "", named[""])
    picture = client_with_ui(CHAT_UI / "public", monkeypatch).get(path)
    assert picture.headers["content-type"] == "image/png"
    size = [int.from_bytes(picture.content[at : at + 4]) for at in (16, 20)]  # The PNG header.
    assert size == [int(named[":width"]), int(named[":height"])] == [1200, 630]
