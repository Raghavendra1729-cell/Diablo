"""The built UI files are cached for good; a missing one never is."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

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
