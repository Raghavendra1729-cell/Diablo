import asyncio

import httpx
import pytest

from src.config import settings
from src.indexing import github
from src.indexing.github import GitHubRateLimited, TreeTruncated

REPO = "owner/name"
API = "https://api.github.com"


def run(coro):
    return asyncio.run(coro)


def test_requests_carry_user_agent_and_optional_token(http_mock, monkeypatch):
    route = http_mock.get(f"{API}/repos/{REPO}/commits/HEAD").respond(
        json={"sha": "abc", "commit": {"committer": {"date": "d"}}}
    )
    monkeypatch.setattr(settings, "github_token", "")
    run(github.commit(REPO, "HEAD"))
    assert route.calls[0].request.headers["user-agent"] == "diablo-indexer"
    assert "authorization" not in route.calls[0].request.headers

    monkeypatch.setattr(settings, "github_token", "tok")
    run(github.commit(REPO, "HEAD"))
    assert route.calls[1].request.headers["authorization"] == "Bearer tok"


def test_list_tree_returns_blobs_only(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/git/trees/sha1", params={"recursive": "1"}).respond(
        json={
            "truncated": False,
            "tree": [
                {"path": "src", "type": "tree", "sha": "t1"},
                {"path": "src/a.py", "type": "blob", "sha": "b1", "size": 12},
                {"path": "vendor", "type": "commit", "sha": "c1"},
            ],
        }
    )
    files = run(github.list_tree(REPO, "sha1"))
    assert [(f.path, f.size, f.blob_sha) for f in files] == [("src/a.py", 12, "b1")]


def test_list_tree_raises_when_truncated(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/git/trees/sha1").respond(json={"truncated": True, "tree": []})
    with pytest.raises(TreeTruncated):
        run(github.list_tree(REPO, "sha1"))


def test_compare_maps_files(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/compare/old...new").respond(
        json={
            "status": "ahead",
            "files": [
                {"status": "added", "filename": "a.py", "sha": "b1"},
                {"status": "renamed", "filename": "new.py", "previous_filename": "old.py", "sha": "b2"},
                {"status": "removed", "filename": "gone.py", "sha": "b3"},
            ],
        }
    )
    result = run(github.compare(REPO, "old", "new"))
    assert not result.needs_full
    assert [(f.status, f.path, f.previous_path, f.blob_sha) for f in result.files] == [
        ("added", "a.py", None, "b1"),
        ("renamed", "new.py", "old.py", "b2"),
        ("removed", "gone.py", None, "b3"),
    ]


def test_compare_with_299_files_is_read_and_300_is_needs_full(http_mock):
    def files(n):
        return {
            "status": "ahead",
            "files": [{"status": "modified", "filename": f"f{i}.py", "sha": "s"} for i in range(n)],
        }

    route = http_mock.get(f"{API}/repos/{REPO}/compare/old...new")
    route.side_effect = [httpx.Response(200, json=files(299)), httpx.Response(200, json=files(300))]
    small = run(github.compare(REPO, "old", "new"))
    assert not small.needs_full and len(small.files) == 299
    assert run(github.compare(REPO, "old", "new")).needs_full
    assert route.call_count == 2


def test_compare_with_unknown_before_commit_is_needs_full(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/compare/old...new").respond(404)
    assert run(github.compare(REPO, "old", "new")).needs_full


@pytest.mark.parametrize("status", ["diverged", "behind", "identical"])
def test_compare_that_is_not_ahead_needs_a_full_index(http_mock, status):
    http_mock.get(f"{API}/repos/{REPO}/compare/old...new").respond(
        json={"status": status, "files": [{"status": "added", "filename": "a.py", "sha": "b1"}]}
    )
    assert run(github.compare(REPO, "old", "new")).needs_full


def test_fetch_text_is_none_for_a_file_over_the_limit_without_reading_it(http_mock):
    url = f"https://raw.githubusercontent.com/{REPO}/sha1/big.json"
    http_mock.get(url).respond(content=b"x" * 50, headers={"content-length": "50"})
    assert run(github.fetch_text(REPO, "sha1", "big.json", 49)) is None
    assert run(github.fetch_text(REPO, "sha1", "big.json", 50)) == "x" * 50
    assert run(github.fetch_text(REPO, "sha1", "big.json")) == "x" * 50


def test_fetch_text_caps_a_body_without_content_length(http_mock):
    url = f"https://raw.githubusercontent.com/{REPO}/sha1/chunked.txt"

    async def chunks():
        yield b"x" * 30
        yield b"x" * 30

    http_mock.get(url).respond(content=chunks())
    assert run(github.fetch_text(REPO, "sha1", "chunked.txt", 50)) is None


def test_fetch_text_caps_the_decompressed_size_of_a_gzip_body(http_mock):
    import gzip

    url = f"https://raw.githubusercontent.com/{REPO}/sha1/bomb.txt"
    packed = gzip.compress(b"x" * 100_000)
    assert len(packed) < 1000
    http_mock.get(url).respond(content=packed, headers={"content-encoding": "gzip"})
    assert run(github.fetch_text(REPO, "sha1", "bomb.txt", 1000)) is None


def test_fetch_text_ignores_a_malformed_content_length(http_mock):
    url = f"https://raw.githubusercontent.com/{REPO}/sha1/odd.txt"
    http_mock.get(url).respond(content=b"hello", headers={"content-length": "abc"})
    assert run(github.fetch_text(REPO, "sha1", "odd.txt", 100)) == "hello"


def test_fetch_text_returns_text_and_none_for_binary(http_mock):
    http_mock.get(f"https://raw.githubusercontent.com/{REPO}/sha1/src/a%20b.py").respond(text="print('é')\n")
    http_mock.get(f"https://raw.githubusercontent.com/{REPO}/sha1/bin.dat").respond(content=b"\xff\xfe\x00bad")
    assert run(github.fetch_text(REPO, "sha1", "src/a b.py")) == "print('é')\n"
    assert run(github.fetch_text(REPO, "sha1", "bin.dat")) is None


def test_rate_limit_raises_with_reset_time(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/commits/HEAD").respond(
        403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1900000000"}
    )
    with pytest.raises(GitHubRateLimited) as err:
        run(github.commit(REPO, "HEAD"))
    assert err.value.reset_at == 1900000000


def test_429_with_retry_after_is_rate_limited(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/commits/HEAD").respond(429, headers={"retry-after": "30"})
    with pytest.raises(GitHubRateLimited):
        run(github.commit(REPO, "HEAD"))


def test_plain_403_is_an_ordinary_http_error(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/commits/HEAD").respond(403, headers={"x-ratelimit-remaining": "40"})
    with pytest.raises(httpx.HTTPStatusError):
        run(github.commit(REPO, "HEAD"))


@pytest.fixture
def waits(monkeypatch) -> list[float]:
    """The backoff waits, recorded and not slept."""
    seen = []
    real_sleep = asyncio.sleep

    def sleep(seconds):
        seen.append(seconds)
        return real_sleep(0)

    monkeypatch.setattr(github.asyncio, "sleep", sleep)
    return seen


RAW_FILE = (f"{github.RAW}/{REPO}/abc/a.py", lambda: github.fetch_text(REPO, "abc", "a.py"))
API_CALL = (f"{API}/repos/{REPO}/commits/HEAD", lambda: github.commit(REPO, "HEAD"))
COMMIT_BODY = {"sha": "abc", "commit": {"committer": {"date": "d"}}}
both_paths = pytest.mark.parametrize("url, call", [RAW_FILE, API_CALL], ids=["raw", "api"])


@both_paths
@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_a_server_error_is_retried(http_mock, waits, url, call, status):
    route = http_mock.get(url).mock(side_effect=[httpx.Response(status), httpx.Response(200, json=COMMIT_BODY)])
    assert run(call())
    assert route.call_count == 2


@both_paths
@pytest.mark.parametrize("status, calls", [(503, 5), (404, 1), (403, 1)])
def test_only_server_errors_use_up_the_attempts(http_mock, waits, url, call, status, calls):
    route = http_mock.get(url).respond(status)
    with pytest.raises(httpx.HTTPStatusError) as err:
        run(call())
    assert err.value.response.status_code == status
    assert route.call_count == calls
    assert sum(waits) <= 30


@both_paths
def test_a_rate_limit_is_not_retried(http_mock, waits, url, call):
    route = http_mock.get(url).respond(429, headers={"retry-after": "30"})
    with pytest.raises(GitHubRateLimited):
        run(call())
    assert route.call_count == 1


@pytest.mark.parametrize("header, low, high", [("7", 7, 7), ("3600", 0.5, 1.5), ("soon", 0.5, 1.5)])
def test_only_a_short_retry_after_is_honoured(http_mock, waits, header, low, high):
    url, call = RAW_FILE
    http_mock.get(url).mock(
        side_effect=[httpx.Response(503, headers={"retry-after": header}), httpx.Response(200, text="ok")]
    )
    assert run(call()) == "ok"
    assert len(waits) == 1 and low <= waits[0] <= high


def test_a_connection_that_keeps_dropping_is_tried_three_times(http_mock, waits):
    url, call = RAW_FILE
    route = http_mock.get(url).mock(side_effect=httpx.ConnectTimeout("dropped"))
    with pytest.raises(httpx.ConnectTimeout):
        run(call())
    assert route.call_count == 3


def test_fetch_retries_a_dropped_connection(http_mock, waits):
    route = http_mock.get(f"{github.RAW}/o/r/abc/a.py").mock(
        side_effect=[httpx.ConnectTimeout("dropped"), httpx.Response(200, text="print(1)")]
    )
    assert run(github.fetch_text("o/r", "abc", "a.py")) == "print(1)"
    assert route.call_count == 2


@pytest.fixture
def fresh_owner_cache(monkeypatch):
    monkeypatch.setattr(github, "_owner_repos_cache", {})


def test_commit_returns_sha_and_committer_date(http_mock):
    http_mock.get(f"{API}/repos/{REPO}/commits/HEAD").respond(
        json={"sha": "abc123", "commit": {"committer": {"date": "2026-03-21T10:00:00Z"}}}
    )
    assert run(github.commit(REPO, "HEAD")) == ("abc123", "2026-03-21T10:00:00Z")


def test_repo_facts_asks_for_one_repo(http_mock):
    http_mock.get(f"{API}/repos/me/x").respond(
        json={
            "description": "d",
            "fork": True,
            "pushed_at": "2026-01-01T00:00:00Z",
            "created_at": "2025-09-23T08:00:00Z",
        }
    )
    assert run(github.repo_facts("me/x")) == {
        "full_name": None,
        "archived": False,
        "private": False,
        "description": "d",
        "fork": True,
        "pushed_at": "2026-01-01T00:00:00Z",
        "created_at": "2025-09-23T08:00:00Z",
    }


def test_owner_repos_gives_description_and_fork_flag_in_one_call(http_mock, fresh_owner_cache):
    route = http_mock.get(f"{API}/users/me/repos", params={"per_page": "100", "type": "owner"}).respond(
        json=[
            {
                "full_name": "me/One",
                "description": "first",
                "fork": False,
                "pushed_at": "2026-03-21T10:00:00Z",
                "created_at": "2025-09-23T08:00:00Z",
            },
            {"full_name": "me/Two", "description": None, "fork": True, "pushed_at": None},
        ]
    )
    repos = run(github.owner_repos("me"))
    assert repos == {
        "me/one": {
            "full_name": "me/One",
            "archived": False,
            "private": False,
            "description": "first",
            "fork": False,
            "pushed_at": "2026-03-21T10:00:00Z",
            "created_at": "2025-09-23T08:00:00Z",
        },
        "me/two": {
            "full_name": "me/Two",
            "archived": False,
            "private": False,
            "description": None,
            "fork": True,
            "pushed_at": None,
            "created_at": None,
        },
    }
    assert run(github.owner_repos("me")) is repos
    assert route.call_count == 1


def test_owner_repos_is_fetched_again_after_five_minutes(http_mock, fresh_owner_cache):
    route = http_mock.get(f"{API}/users/me/repos").respond(json=[])
    run(github.owner_repos("me"))
    stamp, repos = github._owner_repos_cache["me"]
    github._owner_repos_cache["me"] = (stamp - github.OWNER_REPOS_TTL_S - 1, repos)
    run(github.owner_repos("me"))
    assert route.call_count == 2


def test_owner_repos_rate_limit_raises(http_mock, fresh_owner_cache):
    http_mock.get(f"{API}/users/me/repos").respond(429, headers={"retry-after": "30"})
    with pytest.raises(GitHubRateLimited):
        run(github.owner_repos("me"))


@pytest.mark.parametrize(
    ("answer", "public"),
    [
        (httpx.Response(200, json={"fork": False, "private": False}), True),
        (httpx.Response(200, json={"fork": False, "private": True}), False),
        (httpx.Response(404), False),
    ],
)
def test_a_repo_is_public_only_when_github_says_so(http_mock, answer, public):
    http_mock.get(f"{API}/repos/me/x").mock(return_value=answer)
    assert run(github.is_public("me/x")) is public


@pytest.mark.parametrize(
    ("answer", "public"),
    [
        (httpx.Response(200, json={"fork": False, "private": False}), True),
        (httpx.Response(200, json={"fork": False, "private": True}), False),
        (httpx.Response(404), False),
    ],
)
def test_a_renamed_repo_is_judged_by_what_it_is_now(http_mock, answer, public):
    moved = httpx.Response(301, headers={"location": f"{API}/repositories/7"})
    http_mock.get(f"{API}/repos/me/x").mock(return_value=moved)
    http_mock.get(f"{API}/repositories/7").mock(return_value=answer)
    assert run(github.is_public("me/x")) is public


@pytest.mark.parametrize(
    "answer",
    [httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1"}), httpx.Response(500), None],
)
def test_an_outage_is_not_an_answer_about_visibility(http_mock, monkeypatch, answer):
    monkeypatch.setattr(github, "_backoff", lambda attempt, error: 0)
    route = http_mock.get(f"{API}/repos/me/x")
    if answer is None:
        route.mock(side_effect=httpx.ReadTimeout("slow"))
    else:
        route.mock(return_value=answer)
    with pytest.raises((GitHubRateLimited, httpx.HTTPError)):
        run(github.is_public("me/x"))
