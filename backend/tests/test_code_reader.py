import asyncio

import httpx
import pytest
import respx
from qdrant_client import models

from src.config import settings
from src.indexing import github
from src.indexing.filters import MAX_FILE_BYTES
from src.indexing.github import FileChange
from src.retrieval import code_reader, retriever
from src.retrieval.retriever import RetrievedChunk
from src.vectordb import vector_store
from tests import fakes

pytestmark = pytest.mark.integration

REPO = "me/demo"
SHA = "a" * 40
RAW = "https://raw.githubusercontent.com"


@pytest.fixture(autouse=True)
def http_mock(store):
    """Qdrant is real here; GitHub raw files are faked."""
    from urllib.parse import urlparse

    qdrant = urlparse(settings.qdrant_url)
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        mock.route(host=qdrant.hostname, port=qdrant.port).pass_through()
        yield mock


@pytest.fixture(autouse=True)
def clean_cache(monkeypatch):
    monkeypatch.setattr(code_reader, "_cache", code_reader.OrderedDict())


@pytest.fixture
def repo(embed, monkeypatch):
    """Indexes files (path -> text) as me/demo at SHA. Returns what owner_repos answers with."""
    from src.indexing import indexer

    facts = fakes.github_facts(monkeypatch)

    def index(files: dict[str, str], repo=REPO):
        async def fetch_text(repo, sha, path, max_bytes=None):
            return files[path]

        with monkeypatch.context() as patch:
            patch.setattr(github, "fetch_text", fetch_text)
            changes = [FileChange("added", p, None, f"blob-{p}") for p in files]
            asyncio.run(indexer.apply_changes(repo, SHA, changes, None))

    index.facts = facts
    return index


@pytest.fixture
def old_repo(repo):
    """Files indexed before the source was kept with the card, so their text has to come from GitHub."""

    def index(files: dict[str, str]):
        repo(files)
        vector_store.get_client().delete_payload(settings.collection, ["source"], points=models.Filter(), wait=True)

    return index


def stored_sources():
    points, _ = vector_store.get_client().scroll(settings.collection, limit=100, with_payload=True)
    return {p.payload["path"]: p.payload["source"] for p in points if "source" in p.payload}


def serve(http_mock, path, text, status=200):
    return http_mock.get(f"{RAW}/{REPO}/{SHA}/{path}").respond(status, content=text.encode())


def read(*args, **kwargs):
    return asyncio.run(code_reader.read_file(*args, **kwargs))


def numbered(n):
    return "\n".join(f"line {i}" for i in range(1, n + 1))


def test_read_file_returns_the_lines_with_range_sha_and_origin(old_repo, http_mock):
    old_repo({"src/app.py": numbered(300)})
    serve(http_mock, "src/app.py", numbered(300))
    result = read("demo", "src/app.py")
    chunk = result.chunk
    assert (chunk.start_line, chunk.end_line, chunk.sha, chunk.origin, chunk.kind) == (1, 120, SHA, "own", "code")
    assert chunk.text.splitlines()[0] == "line 1" and chunk.text.splitlines()[-1] == "line 120"
    assert result.total_lines == 300
    assert result.as_text().startswith("[Code: demo/src/app.py lines 1-120]\nline 1")


def test_read_file_can_start_further_down_and_stops_at_the_end(old_repo, http_mock):
    old_repo({"src/app.py": numbered(300)})
    serve(http_mock, "src/app.py", numbered(300))
    chunk = read("me/demo", "src/app.py", start_line=250).chunk
    assert (chunk.start_line, chunk.end_line) == (250, 300)
    assert read("me/demo", "src/app.py", start_line=301).error == "the file has only 300 lines"


def test_read_file_reads_docs_too(repo, http_mock):
    repo({"README.md": "# Demo\nhello\n"})
    serve(http_mock, "README.md", "# Demo\nhello\n")
    assert read("demo", "README.md").chunk.text == "# Demo\nhello"


def test_unknown_repo_and_unknown_path_make_no_request(repo, http_mock):
    repo({"a.py": "x = 1\n"})
    route = http_mock.get(url__startswith=RAW)
    assert read("nothing", "a.py").error == "unknown repository"
    assert read("demo", "b.py").error == "no such file in the index"
    assert read("demo", "").error == "no such file in the index"
    assert not route.called


@pytest.mark.parametrize("path", ["../a.py", "./a.py", "src/../a.py", "/a.py", "https://evil.example/a.py"])
def test_paths_that_are_not_an_exact_stored_path_are_refused_without_a_request(repo, http_mock, path):
    repo({"a.py": "x = 1\n"})
    route = http_mock.get(url__startswith=RAW)
    assert read("demo", path).chunk is None
    assert not route.called


def test_a_file_over_the_size_cap_is_refused_without_a_request(old_repo, http_mock, monkeypatch):
    old_repo({"a.py": "x = 1\n"})
    route = http_mock.get(url__startswith=RAW)
    real = vector_store.stored_file
    monkeypatch.setattr(vector_store, "stored_file", lambda r, p: {**real(r, p), "size": MAX_FILE_BYTES + 1})
    assert read("demo", "a.py").error == "the file is too large"
    assert not route.called


def test_a_file_that_grew_past_the_cap_is_refused(repo, http_mock):
    repo({"README.md": "# Demo\n"})
    serve(http_mock, "README.md", "x" * (MAX_FILE_BYTES + 1))
    assert read("demo", "README.md").error == "the file is not text or is too large"


def test_a_file_with_a_secret_is_refused(old_repo, http_mock):
    old_repo({"a.py": "x = 1\n"})
    serve(http_mock, "a.py", "KEY = 'AKIAABCDEFGHIJKLMNOP'\n")
    assert read("demo", "a.py").error == "the file matches the secrets filter"


def test_failures_return_a_reason_and_never_raise(old_repo, http_mock):
    old_repo({"a.py": "x = 1\n"})
    serve(http_mock, "a.py", "", status=404)
    assert read("demo", "a.py").error == "the file could not be fetched from GitHub"
    http_mock.get(f"{RAW}/{REPO}/{SHA}/a.py").mock(side_effect=httpx.ConnectError("down"))
    assert read("demo", "a.py").chunk is None


def test_a_slow_github_times_out(old_repo, http_mock, monkeypatch):
    old_repo({"a.py": "x = 1\n"})
    monkeypatch.setattr(code_reader, "FETCH_TIMEOUT_S", 0.05)

    async def slow(repo, sha, path, max_bytes=None):
        await asyncio.sleep(1)

    monkeypatch.setattr(github, "fetch_text", slow)
    assert read("demo", "a.py").error == "GitHub did not answer in time"


def test_a_second_read_of_the_same_file_makes_no_request(old_repo, http_mock):
    old_repo({"a.py": numbered(10)})
    route = serve(http_mock, "a.py", numbered(10))
    read("demo", "a.py")
    assert read("demo", "a.py", start_line=3).chunk.start_line == 3
    assert route.call_count == 1


def test_the_least_recently_used_file_leaves_a_full_cache(old_repo, http_mock, monkeypatch):
    monkeypatch.setattr(code_reader, "CACHE_FILES", 3)
    texts = {f"f{i}.py": "x = 1\n" for i in range(4)}
    old_repo(texts)
    routes = {p: serve(http_mock, p, t) for p, t in texts.items()}
    for path in texts:
        read("demo", path)
    assert [path for _, _, path in code_reader._cache] == ["f1.py", "f2.py", "f3.py"]
    assert [r.call_count for r in routes.values()] == [1, 1, 1, 1]


def test_an_indexed_file_is_read_without_asking_github(repo, http_mock):
    repo({"a.py": numbered(10)})
    route = http_mock.get(url__startswith=RAW)
    assert read("demo", "a.py").chunk.text == numbered(10)
    assert question_read(card("a.py"), "what does it do").text == numbered(10)
    assert not route.called


def test_the_stored_text_is_not_used_for_another_commit(repo, http_mock):
    repo({"a.py": "old = 1"})
    http_mock.get(f"{RAW}/{REPO}/{'b' * 40}/a.py").respond(content=b"new = 2")
    assert question_read(card("a.py", sha="b" * 40), "what does it do").text == "new = 2"
    assert stored_sources() == {"a.py": "old = 1"}


def test_search_results_do_not_carry_the_stored_text(repo):
    repo({"a.py": "def pour_coffee(): pass"})
    found = vector_store.search_sparse(retriever.embedder.embed_query_sparse("pour coffee"), 5)
    assert found and all("source" not in p.payload for p in found)


def test_a_file_read_from_github_is_kept_for_the_next_restart(old_repo, http_mock, monkeypatch):
    old_repo({"a.py": numbered(10)})
    route = serve(http_mock, "a.py", numbered(10))
    read("demo", "a.py")
    monkeypatch.setattr(code_reader, "_cache", code_reader.OrderedDict())
    assert read("demo", "a.py").chunk.text == numbered(10)
    assert route.call_count == 1


def test_a_file_with_a_secret_is_not_kept(old_repo, http_mock):
    old_repo({"a.py": "x = 1\n"})
    serve(http_mock, "a.py", "KEY = 'AKIAABCDEFGHIJKLMNOP'\n")
    read("demo", "a.py")
    assert stored_sources() == {}


def test_a_stored_text_is_checked_for_secrets_again_when_it_is_read(old_repo, http_mock):
    """The filter may have learned a new pattern since the file was indexed."""
    old_repo({"a.py": "x = 1\n"})
    secret = "KEY = 'AKIAABCDEFGHIJKLMNOP'\n"
    vector_store.keep_source(REPO, "a.py", SHA, secret)
    serve(http_mock, "a.py", secret)
    assert read("demo", "a.py").error == "the file matches the secrets filter"
    assert question_read(card("a.py"), "what is the key") is None


def test_missing_sources_are_filled_once(old_repo, http_mock):
    texts = {"a.py": numbered(10), "b.py": numbered(5), "README.md": "# Demo\n"}
    old_repo(texts)
    routes = {p: serve(http_mock, p, t) for p, t in texts.items()}
    assert asyncio.run(code_reader.fill_sources()) == 2
    assert stored_sources() == {"a.py": numbered(10), "b.py": numbered(5)}
    assert asyncio.run(code_reader.fill_sources()) == 0
    assert [routes[p].call_count for p in texts] == [1, 1, 0]


def test_filling_stops_when_github_keeps_failing(old_repo, http_mock, monkeypatch):
    monkeypatch.setattr(code_reader, "FILL_MAX_FAILURES", 2)
    old_repo({f"f{i}.py": "x = 1\n" for i in range(12)})
    route = http_mock.get(url__startswith=RAW).respond(404)
    assert asyncio.run(code_reader.fill_sources()) == 0
    assert route.call_count <= 2 + code_reader.FILL_CONCURRENCY


def test_third_party_origin_is_carried_through(repo, http_mock):
    repo.facts["me/demo"] = {"description": None, "fork": True}
    repo({"b.py": "y = 2\n"})
    serve(http_mock, "b.py", "y = 2\n")
    result = read("demo", "b.py")
    assert result.chunk.origin == "third_party"
    assert "text written by or about other people" in result.as_text().splitlines()[0]


def card(path, text="card", sha=SHA, origin="own"):
    return RetrievedChunk(REPO, path, sha, 1, 100, "file_card", text, 0.7, 2, origin)


def question_read(card_chunk, question):
    return asyncio.run(code_reader.read_for_question(card_chunk, question))


def test_a_short_file_is_read_whole(repo, http_mock):
    serve(http_mock, "a.py", numbered(60))
    chunk = question_read(card("a.py"), "what does it do")
    assert (chunk.kind, chunk.start_line, chunk.end_line) == ("code", 1, 60)
    assert (chunk.score, chunk.rank, chunk.sha, chunk.repo, chunk.path) == (0.7, 2, SHA, REPO, "a.py")


def test_the_window_starts_at_a_symbol_the_question_names(repo, http_mock):
    lines = [f"x{i} = {i}" for i in range(1, 301)]
    lines[149] = "def handle_message(msg):"
    lines[40] = "def init_socket(io):"
    serve(http_mock, "s.py", "\n".join(lines))
    chunk = question_read(card("s.py"), "How does handleMessage work?")
    assert (chunk.start_line, chunk.end_line) == (150, 229)
    assert chunk.text.splitlines()[0] == "def handle_message(msg):"


def test_a_symbol_near_the_end_gives_a_window_that_still_holds_it(repo, http_mock):
    lines = [f"x{i} = {i}" for i in range(1, 101)]
    lines[94] = "def last_one():"
    serve(http_mock, "s.py", "\n".join(lines))
    chunk = question_read(card("s.py"), "what is last_one")
    assert (chunk.start_line, chunk.end_line) == (21, 100)
    assert "def last_one():" in chunk.text


def test_without_a_symbol_the_window_sharing_most_terms_wins(repo, http_mock):
    lines = [f"filler {i}" for i in range(1, 301)]
    lines[199:203] = ["rate limiter token bucket", "refill tokens", "bucket capacity", "limiter"]
    serve(http_mock, "s.py", "\n".join(lines))
    chunk = question_read(card("s.py"), "how does the rate limiter refill its token bucket")
    assert chunk.start_line <= 200 and chunk.end_line >= 203
    assert chunk.end_line - chunk.start_line + 1 == 80


def test_with_no_shared_terms_the_window_is_the_top_of_the_file(repo, http_mock):
    serve(http_mock, "s.py", numbered(300))
    chunk = question_read(card("s.py"), "zebra giraffe")
    assert (chunk.start_line, chunk.end_line) == (1, 80)


def test_read_for_question_carries_origin_and_gives_up_quietly(repo, http_mock):
    serve(http_mock, "a.py", numbered(10))
    assert question_read(card("a.py", origin="third_party"), "q").origin == "third_party"
    assert question_read(RetrievedChunk(REPO, "a.py", SHA, 1, 5, "doc", "t", 0.1, 1), "q") is None
    serve(http_mock, "gone.py", "", status=404)
    assert question_read(card("gone.py"), "q") is None
    serve(http_mock, "secret.py", "KEY = 'AKIAABCDEFGHIJKLMNOP'\n")
    assert question_read(card("secret.py"), "q") is None


def test_it_uses_the_same_cache_as_read_file(old_repo, http_mock):
    old_repo({"a.py": numbered(10)})
    route = serve(http_mock, "a.py", numbered(10))
    read("demo", "a.py")
    question_read(card("a.py"), "q")
    assert route.call_count == 1


def test_resolve_repo_is_used_for_names(repo, http_mock):
    repo({"a.py": "x = 1\n"})
    assert retriever.resolve_repo("DEMO") == REPO


def test_a_head_read_is_never_cached(repo, http_mock):
    repo({"a.py": numbered(10)})
    route = http_mock.get(f"{RAW}/{REPO}/HEAD/a.py").respond(200, content=numbered(10).encode())
    chunk = card("a.py", sha="HEAD")
    question_read(chunk, "q")
    question_read(chunk, "q")
    assert route.call_count == 2


def test_the_last_window_is_tried_when_the_file_length_is_not_a_multiple_of_the_step(repo, http_mock):
    lines = [f"filler {i}" for i in range(1, 96)]
    lines[90:94] = ["rate limiter token bucket", "refill tokens", "bucket capacity", "limiter"]
    serve(http_mock, "s.py", "\n".join(lines))
    chunk = question_read(card("s.py"), "how does the rate limiter refill its token bucket")
    assert (chunk.start_line, chunk.end_line) == (16, 95)


def test_a_symbol_with_a_short_name_is_not_a_match(repo, http_mock):
    lines = [f"filler {i}" for i in range(1, 301)]
    lines[149] = "def run(x):"
    serve(http_mock, "s.py", "\n".join(lines))
    chunk = question_read(card("s.py"), "what does run do")
    assert chunk.start_line != 150
