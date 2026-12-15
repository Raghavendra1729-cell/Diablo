import importlib.util
import json
from pathlib import Path

import httpx
import pytest
import yaml

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "register_webhooks.py"
API = "https://api.github.com"
PUBLIC_URL = "https://diablo.example.com"
WEBHOOK_URL = f"{PUBLIC_URL}/webhooks/github"
TOKEN = "ghp_super_secret_token_123"
SECRET = "whsec_super_secret_value_456"


def _load_module():
    spec = importlib.util.spec_from_file_location("register_webhooks", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rw = _load_module()


def _write_repos(tmp_path: Path, entries: list[dict]) -> Path:
    path = tmp_path / "repos.yaml"
    path.write_text(yaml.safe_dump({"repos": entries}))
    return path


def _set_env(monkeypatch, public_url: str = PUBLIC_URL) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("PUBLIC_URL", public_url)


def _hook_payload(
    hook_id: int = 10,
    url: str = WEBHOOK_URL,
    active: bool = True,
    content_type: str = "json",
    events: list[str] | None = None,
    last_code: int | None = 200,
) -> dict:
    return {
        "id": hook_id,
        "active": active,
        "events": ["push"] if events is None else events,
        "config": {"url": url, "content_type": content_type, "insecure_ssl": "0"},
        "last_response": {"code": last_code, "status": "active"},
    }


@pytest.mark.parametrize("missing_var", ["GITHUB_TOKEN", "GITHUB_WEBHOOK_SECRET", "PUBLIC_URL"])
def test_missing_env_exits_2(monkeypatch, capsys, missing_var):
    _set_env(monkeypatch)
    monkeypatch.delenv(missing_var)

    assert rw.main([]) == 2
    out = capsys.readouterr()
    assert missing_var in out.err
    assert TOKEN not in out.out + out.err
    assert SECRET not in out.out + out.err


def test_creates_missing_hook_and_never_prints_secrets(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch, public_url=f"{PUBLIC_URL}/")
    repos_file = _write_repos(tmp_path, [{"repo": "owner/app"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    http_mock.get(f"{API}/repos/owner/app/hooks").respond(json=[])
    create_route = http_mock.post(f"{API}/repos/owner/app/hooks").respond(201, json=_hook_payload(hook_id=42))
    ping_route = http_mock.post(f"{API}/repos/owner/app/hooks/42/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/app/hooks/42").respond(json=_hook_payload(hook_id=42, last_code=200))

    assert rw.main([]) == 0
    assert create_route.call_count == 1
    assert ping_route.call_count == 1

    req = create_route.calls[0].request
    assert req.headers["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(req.content) == {
        "name": "web",
        "active": True,
        "events": ["push"],
        "config": {"url": WEBHOOK_URL, "content_type": "json", "secret": SECRET, "insecure_ssl": "0"},
    }

    captured = capsys.readouterr()
    assert "owner/app: created (last_response 200)" in captured.out
    assert SECRET not in captured.out
    assert SECRET not in captured.err
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err


def test_existing_correct_hook_is_ok_and_gets_the_current_secret(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    repos_file = _write_repos(tmp_path, [{"repo": "owner/ok-repo"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    other_hook = _hook_payload(hook_id=1, url="https://other.example.com/hook")
    our_hook = _hook_payload(hook_id=7, url=WEBHOOK_URL, last_code=None)
    http_mock.get(f"{API}/repos/owner/ok-repo/hooks").respond(json=[other_hook, our_hook])
    patch_route = http_mock.patch(f"{API}/repos/owner/ok-repo/hooks/7").respond(json=our_hook)
    ping_route = http_mock.post(f"{API}/repos/owner/ok-repo/hooks/7/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/ok-repo/hooks/7").respond(json=our_hook)

    assert rw.main([]) == 0
    assert ping_route.call_count == 1
    assert patch_route.call_count == 1
    assert json.loads(patch_route.calls[0].request.content)["config"]["secret"] == SECRET
    assert "owner/ok-repo: ok\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    "hook_overrides,expected_events",
    [
        ({"active": False}, ["push"]),
        ({"content_type": "form"}, ["push"]),
        ({"events": ["issues"]}, ["issues", "push"]),
    ],
)
def test_misconfigured_hook_is_patched_with_secret(
    http_mock, tmp_path, monkeypatch, capsys, hook_overrides, expected_events
):
    _set_env(monkeypatch)
    repos_file = _write_repos(tmp_path, [{"repo": "owner/fixme"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    broken = _hook_payload(hook_id=9, **hook_overrides)
    http_mock.get(f"{API}/repos/owner/fixme/hooks").respond(json=[broken])
    patch_route = http_mock.patch(f"{API}/repos/owner/fixme/hooks/9").respond(json=_hook_payload(hook_id=9))
    http_mock.post(f"{API}/repos/owner/fixme/hooks/9/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/fixme/hooks/9").respond(json=_hook_payload(hook_id=9, last_code=200))

    assert rw.main([]) == 0
    assert patch_route.call_count == 1
    assert json.loads(patch_route.calls[0].request.content) == {
        "active": True,
        "events": expected_events,
        "config": {"url": WEBHOOK_URL, "content_type": "json", "secret": SECRET, "insecure_ssl": "0"},
    }
    captured = capsys.readouterr()
    assert "owner/fixme: fixed (last_response 200)" in captured.out
    assert SECRET not in captured.out


def test_check_without_hook_fails_and_writes_nothing(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    repos_file = _write_repos(tmp_path, [{"repo": "owner/missing"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    http_mock.get(f"{API}/repos/owner/missing/hooks").respond(json=[])

    assert rw.main(["--check"]) == 1
    assert "owner/missing: failed: no webhook" in capsys.readouterr().out


def test_check_with_inactive_hook_fails_and_writes_nothing(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    repos_file = _write_repos(tmp_path, [{"repo": "owner/paused"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    http_mock.get(f"{API}/repos/owner/paused/hooks").respond(json=[_hook_payload(hook_id=3, active=False)])

    assert rw.main(["--check"]) == 1
    assert "owner/paused: failed: inactive" in capsys.readouterr().out


def test_one_404_and_one_ok_continues_and_exits_1(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    repos_file = _write_repos(tmp_path, [{"repo": "owner/gone"}, {"repo": "owner/good"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    http_mock.get(f"{API}/repos/owner/gone/hooks").respond(404, json={"message": "Not Found"})
    http_mock.get(f"{API}/repos/owner/good/hooks").respond(json=[_hook_payload(hook_id=5)])
    http_mock.patch(f"{API}/repos/owner/good/hooks/5").respond(json=_hook_payload(hook_id=5))
    http_mock.post(f"{API}/repos/owner/good/hooks/5/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/good/hooks/5").respond(json=_hook_payload(hook_id=5, last_code=200))

    assert rw.main([]) == 1
    out = capsys.readouterr().out
    assert "owner/gone: failed: HTTP 404: Not Found" in out
    assert "owner/good: ok (last_response 200)" in out
    assert "1 ok, 1 failed" in out


def test_network_error_marks_repo_failed_and_continues(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    repos_file = _write_repos(tmp_path, [{"repo": "owner/flaky"}, {"repo": "owner/good"}])
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    http_mock.get(f"{API}/repos/owner/flaky/hooks").mock(side_effect=httpx.ConnectTimeout("timed out"))
    http_mock.get(f"{API}/repos/owner/good/hooks").respond(json=[_hook_payload(hook_id=5)])
    http_mock.patch(f"{API}/repos/owner/good/hooks/5").respond(json=_hook_payload(hook_id=5))
    http_mock.post(f"{API}/repos/owner/good/hooks/5/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/good/hooks/5").respond(json=_hook_payload(hook_id=5, last_code=200))

    assert rw.main([]) == 1
    out = capsys.readouterr().out
    assert "owner/flaky: failed: timed out" in out
    assert "owner/good: ok (last_response 200)" in out


def test_disabled_repo_is_skipped(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    repos_file = _write_repos(
        tmp_path,
        [
            {"repo": "owner/skipped", "enabled": False},
            {"repo": "owner/active", "enabled": True},
        ],
    )
    monkeypatch.setattr(rw, "REPOS_YAML", repos_file)

    assert rw.load_repos(repos_file) == ["owner/active"]

    http_mock.get(f"{API}/repos/owner/active/hooks").respond(json=[_hook_payload(hook_id=12)])
    http_mock.patch(f"{API}/repos/owner/active/hooks/12").respond(json=_hook_payload(hook_id=12))
    http_mock.post(f"{API}/repos/owner/active/hooks/12/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/active/hooks/12").respond(json=_hook_payload(hook_id=12, last_code=200))

    assert rw.main([]) == 0
    out = capsys.readouterr().out
    assert "owner/skipped" not in out
    assert "owner/active: ok (last_response 200)" in out


def test_check_never_patches_a_correct_hook(http_mock, tmp_path, monkeypatch, capsys):
    _set_env(monkeypatch)
    monkeypatch.setattr(rw, "REPOS_YAML", _write_repos(tmp_path, [{"repo": "owner/ok-repo"}]))
    hook = _hook_payload(hook_id=7)
    http_mock.get(f"{API}/repos/owner/ok-repo/hooks").respond(json=[hook])
    http_mock.post(f"{API}/repos/owner/ok-repo/hooks/7/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/ok-repo/hooks/7").respond(json=hook)

    assert rw.main(["--check"]) == 0


@pytest.mark.parametrize("code", [401, 500])
def test_a_failing_last_response_after_the_ping_fails_the_run(http_mock, tmp_path, monkeypatch, capsys, code):
    _set_env(monkeypatch)
    monkeypatch.setattr(rw, "REPOS_YAML", _write_repos(tmp_path, [{"repo": "owner/bad"}]))
    http_mock.get(f"{API}/repos/owner/bad/hooks").respond(json=[_hook_payload(hook_id=5)])
    http_mock.patch(f"{API}/repos/owner/bad/hooks/5").respond(json=_hook_payload(hook_id=5))
    http_mock.post(f"{API}/repos/owner/bad/hooks/5/pings").respond(204)
    http_mock.get(f"{API}/repos/owner/bad/hooks/5").respond(json=_hook_payload(hook_id=5, last_code=code))

    assert rw.main([]) == 1
    assert f"owner/bad: failed: last_response {code}" in capsys.readouterr().out
