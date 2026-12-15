from src import config


def test_git_sha_env_wins_over_version_file(monkeypatch, tmp_path):
    (tmp_path / "VERSION").write_text("fromfile\n")
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setenv("GIT_SHA", "fromenv")
    assert config.Settings.__dataclass_fields__["git_sha"].default_factory() == "fromenv"


def test_git_sha_falls_back_to_version_file(monkeypatch, tmp_path):
    (tmp_path / "VERSION").write_text("abc1234\n")
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.delenv("GIT_SHA", raising=False)
    assert config.Settings.__dataclass_fields__["git_sha"].default_factory() == "abc1234"


def test_git_sha_falls_back_to_git(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.delenv("GIT_SHA", raising=False)
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["cwd"] = cmd, kwargs["cwd"]
        return config.subprocess.CompletedProcess(cmd, 0, stdout="9f8e7d6\n", stderr="")

    monkeypatch.setattr(config.subprocess, "run", fake_run)
    assert config.Settings.__dataclass_fields__["git_sha"].default_factory() == "9f8e7d6"
    assert seen["cmd"] == ["git", "rev-parse", "--short", "HEAD"] and seen["cwd"] == tmp_path


def test_git_sha_is_dev_when_git_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.delenv("GIT_SHA", raising=False)

    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(config.subprocess, "run", no_git)
    assert config.Settings.__dataclass_fields__["git_sha"].default_factory() == "dev"
