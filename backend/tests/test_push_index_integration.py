"""Webhook, worker, admin and status against a real Postgres and Qdrant.
GitHub is faked with respx, the embedder with tests/fakes.py."""

import asyncio
import hashlib
import hmac
import json
from pathlib import Path
from datetime import datetime, timezone

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from urllib.parse import urlparse

import main
from src.config import settings
from src.db import jobs
from src.embeddings import embedder
from src.indexing import github, worker
from src.retrieval import retriever
from src.services import status_service
from tests import pg as pgdb

pytestmark = pytest.mark.integration

SECRET = "whsecret"
ADMIN_KEY = "k" * 32
BEFORE, AFTER, HEAD = "b" * 40, "a" * 40, "h" * 40


@pytest.fixture(autouse=True)
def http_mock():
    """Replaces the conftest fixture that blocks all real HTTP, Qdrant is real here."""
    yield


class FakeGitHub:
    def __init__(self, mock: respx.MockRouter):
        self.files: dict[str, str] = {}
        self.changes: list[dict] = []
        self.compare_status = 200
        self.compare_state = "ahead"
        self.head = HEAD
        self.truncated = False
        self.tree_status = 200
        self.compare_urls: list[str] = []
        self.tree_calls = 0
        qdrant = urlparse(settings.qdrant_url)
        mock.route(host=qdrant.hostname, port=qdrant.port).pass_through()
        mock.get(url__regex=r"https://api\.github\.com/repos/[^/]+/[^/]+/compare/.+").mock(side_effect=self._compare)
        mock.get(url__regex=r"https://api\.github\.com/repos/[^/]+/[^/]+/git/trees/.+").mock(side_effect=self._tree)
        mock.get(url__regex=r"https://api\.github\.com/users/[^/]+/repos").mock(
            return_value=httpx.Response(200, json=[])
        )
        mock.get(url__regex=r"https://api\.github\.com/repos/[^/]+/[^/]+/commits/.+").mock(side_effect=self._commit)
        mock.get(url__regex=r"https://api\.github\.com/repos/[^/]+/[^/]+$").mock(
            return_value=httpx.Response(200, json={"description": None, "fork": False})
        )
        mock.get(host="raw.githubusercontent.com").mock(side_effect=self._raw)
        mock.route(host="api.github.com").mock(side_effect=AssertionError("unexpected GitHub call"))

    def _commit(self, request):
        return httpx.Response(200, json={"sha": self.head, "commit": {"committer": {"date": "2026-03-21T10:00:00Z"}}})

    def _compare(self, request):
        self.compare_urls.append(str(request.url))
        if self.compare_status != 200:
            return httpx.Response(self.compare_status, json={})
        return httpx.Response(200, json={"status": self.compare_state, "files": self.changes})

    def _tree(self, request):
        self.tree_calls += 1
        if self.tree_status != 200:
            return httpx.Response(self.tree_status, json={})
        tree = [{"type": "blob", "path": p, "size": len(t), "sha": self._blob(p)} for p, t in self.files.items()]
        return httpx.Response(200, json={"tree": tree, "truncated": self.truncated})

    def _raw(self, request):
        path = request.url.path.split("/", 4)[4]
        return httpx.Response(200, content=self.files[path].encode())

    def _blob(self, path):
        return f"blob-{path}-{hashlib.sha1(self.files[path].encode()).hexdigest()[:8]}"

    def add(self, path, text, status="added"):
        self.files[path] = text
        self.changes.append({"status": status, "filename": path, "sha": self._blob(path)})


@pytest.fixture
def gh():
    with respx.mock(assert_all_called=False, assert_all_mocked=False) as mock:
        yield FakeGitHub(mock)


async def _public(repo):
    return True


@pytest.fixture
def app(pg, monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", SECRET)
    monkeypatch.setattr(settings, "admin_key", ADMIN_KEY)
    monkeypatch.setattr(settings, "worker_enabled", False)
    monkeypatch.setattr(github, "is_public", _public)
    monkeypatch.setattr(embedder, "get_embedder", lambda: None)
    monkeypatch.setattr(embedder, "get_sparse_embedder", lambda: None)
    monkeypatch.setattr(status_service, "EVAL_RESULT", Path(pgdb.__file__).with_name("no-such-eval.json"))
    with TestClient(main.app) as client:
        yield client


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def push(
    app,
    delivery="d1",
    ref="refs/heads/main",
    repo="me/demo",
    after=AFTER,
    default_branch="main",
    deleted=False,
    signature=None,
    event="push",
):
    body = json.dumps(
        {
            "ref": ref,
            "before": BEFORE,
            "after": after,
            "deleted": deleted,
            "repository": {"full_name": repo, "default_branch": default_branch},
        }
    ).encode()
    headers = {"X-GitHub-Event": event, "X-GitHub-Delivery": delivery, "X-Hub-Signature-256": signature or sign(body)}
    return app.post("/webhooks/github", content=body, headers=headers)


def counts():
    return (
        pgdb.query("select count(*) as n from webhook_events")[0]["n"],
        pgdb.query("select count(*) as n from index_jobs")[0]["n"],
    )


def metric(result):
    return REGISTRY.get_sample_value("diablo_webhooks_total", {"result": result}) or 0


# webhook


@pytest.mark.parametrize("signature", [None, "sha256=" + "0" * 64, "nonsense", "sha256=\u00e9".encode("latin-1")])
def test_wrong_or_missing_signature_is_401_and_stores_nothing(app, signature):
    pgdb.add_repo()
    body = b'{"ref": "refs/heads/main"}'
    headers = {"X-GitHub-Event": "push", "X-GitHub-Delivery": "d1"}
    if signature:
        headers["X-Hub-Signature-256"] = signature
    before = metric("rejected")
    assert app.post("/webhooks/github", content=body, headers=headers).status_code == 401
    assert counts() == (0, 0)
    assert metric("rejected") == before + 1


def test_signature_made_with_another_secret_is_rejected(app):
    pgdb.add_repo()
    body = json.dumps({"ref": "refs/heads/main"}).encode()
    resp = app.post(
        "/webhooks/github",
        content=body,
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "d1", "X-Hub-Signature-256": sign(body, "other")},
    )
    assert resp.status_code == 401 and counts() == (0, 0)


def test_valid_push_queues_one_job(app):
    pgdb.add_repo()
    before = metric("queued")
    resp = push(app)
    assert resp.status_code == 200
    job = pgdb.query("select * from index_jobs")[0]
    assert resp.json() == {"queued": True, "job_id": job["id"]}
    assert (job["kind"], job["head_sha"], job["status"]) == ("push", None, "queued")
    assert metric("queued") == before + 1


def test_same_delivery_twice_gives_one_event_and_one_job(app):
    pgdb.add_repo()
    first, second = push(app, delivery="same"), push(app, delivery="same")
    assert first.json()["queued"] is True
    assert second.json() == {"queued": False, "reason": "duplicate"}
    assert counts() == (1, 1)


def test_second_push_while_a_job_is_queued_adds_no_job(app):
    pgdb.add_repo()
    first, second = push(app, "d1"), push(app, "d2")
    assert first.json()["queued"] is True
    assert second.json() == {"queued": False, "reason": "already_queued"}
    assert counts() == (2, 1)


def test_push_while_a_job_is_running_queues_one_more(app):
    repo = pgdb.add_repo()
    pgdb.query("update index_jobs set status = 'running' where id = %s", (pgdb.add_job(repo),))
    assert push(app).json()["queued"] is True and counts()[1] == 2


def test_branch_check_uses_the_default_branch_of_the_signed_payload(app):
    pgdb.add_repo()
    other = push(app, "d1", ref="refs/heads/main", default_branch="trunk")
    assert other.json() == {"queued": False, "reason": "ignored"} and counts()[1] == 0
    renamed = push(app, "d2", ref="refs/heads/trunk", default_branch="trunk")
    assert renamed.json()["queued"] is True and counts()[1] == 1


def test_a_garbage_content_length_is_not_a_server_error(app):
    pgdb.add_repo()
    resp = app.post("/webhooks/github", content=b"{}", headers={"X-GitHub-Event": "push", "Content-Length": "abc"})
    assert resp.status_code == 401


def test_a_chunked_body_over_the_cap_is_refused_without_a_length_header(app):
    pgdb.add_repo()
    chunks = (b"x" * 1024 * 1024 for _ in range(6))
    resp = app.post("/webhooks/github", content=chunks, headers={"X-GitHub-Event": "push"})
    assert resp.status_code == 413 and counts() == (0, 0)


def test_body_over_five_megabytes_is_refused_before_it_is_read(app):
    pgdb.add_repo()
    resp = app.post("/webhooks/github", content=b"x" * (5 * 1024 * 1024 + 1), headers={"X-GitHub-Event": "push"})
    assert resp.status_code == 413 and counts() == (0, 0)


def test_pushes_that_do_not_count_are_ignored(app):
    pgdb.add_repo()
    pgdb.add_repo("me/off", enabled=False)
    ignored = [
        push(app, "d1", ref="refs/heads/feature"),
        push(app, "d2", repo="me/unknown"),
        push(app, "d3", repo="me/off"),
        push(app, "d4", deleted=True),
        push(app, "d5", event="ping"),
    ]
    assert all(r.status_code == 200 and r.json() == {"queued": False, "reason": "ignored"} for r in ignored)
    assert counts()[1] == 0


def test_database_down_makes_the_webhook_answer_500(app, monkeypatch):
    pgdb.add_repo()
    monkeypatch.setattr("src.services.webhook_service.get_pool", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert push(app).status_code == 500


def test_nothing_from_the_payload_but_ids_is_stored(app):
    pgdb.add_repo()
    push(app)
    stored = json.dumps(pgdb.query("select * from webhook_events"), default=str) + json.dumps(
        pgdb.query("select * from index_jobs"), default=str
    )
    assert "refs/heads/main" not in stored


# worker: claiming and merging


def test_two_concurrent_claims_take_the_job_once(pg):
    pg_repo = pgdb.add_repo()

    async def go(pool):
        pgdb.add_job(pg_repo)
        return await asyncio.gather(worker._claim(pool), worker._claim(pool))

    results = pgdb.run(go)
    assert sorted(r is None for r in results) == [False, True]


def test_concurrent_claims_never_run_one_repo_twice(pg):
    a, b = pgdb.add_repo("me/a"), pgdb.add_repo("me/b")

    async def go(pool):
        pgdb.add_job(a)
        pgdb.add_job(a)
        pgdb.add_job(b)
        return await asyncio.gather(*(worker._claim(pool) for _ in range(3)))

    results = [r for r in pgdb.run(go) if r]
    assert sorted(repo["full_name"] for _, repo in results) == ["me/a", "me/b"]


def test_a_second_job_of_a_repo_waits_while_the_first_runs(pg):
    repo = pgdb.add_repo()

    async def go(pool):
        pgdb.add_job(repo)
        first = await worker._claim(pool)
        pgdb.add_job(repo)
        return first, await worker._claim(pool)

    first, second = pgdb.run(go)
    assert first is not None and second is None


def test_job_with_a_future_run_after_is_not_claimed(pg):
    repo = pgdb.add_repo()
    job = pgdb.add_job(repo)
    pgdb.query("update index_jobs set run_after = now() + interval '1 hour' where id = %s", (job,))
    assert pgdb.run(worker._claim) is None


def test_queued_jobs_of_a_repo_become_one_run_to_the_head(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    first = pgdb.add_job(repo)
    pgdb.add_job(repo)
    pgdb.add_job(repo, "sweep")
    gh.add("x.py", "x = 1\n")
    assert pgdb.run(worker.process_one) is True
    assert len(gh.compare_urls) == 1 and gh.compare_urls[0].endswith(f"/compare/{BEFORE}...{HEAD}")
    rows = {r["id"]: r for r in pgdb.query("select * from index_jobs")}
    assert rows[first]["status"] == "done" and rows[first]["head_sha"] == HEAD
    merged = [r for r in rows.values() if r["id"] != first]
    assert all(r["status"] == "done" and r["error"] == f"merged into {first}" for r in merged)
    assert pgdb.query("select indexed_sha from repos")[0]["indexed_sha"] == HEAD


def test_a_queued_full_job_makes_the_merged_run_a_full_index(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    pgdb.add_job(repo)
    pgdb.add_job(repo, "full")
    gh.files["x.py"] = "x = 1\n"
    pgdb.run(worker.process_one)
    assert gh.tree_calls == 1 and gh.compare_urls == []


# worker: which path runs


@pytest.mark.parametrize("kind, indexed_sha", [("full", BEFORE), ("full", HEAD), ("push", None), ("sweep", None)])
def test_full_jobs_and_repos_without_an_index_reindex_the_whole_repo(pg, embed, store, gh, kind, indexed_sha):
    repo = pgdb.add_repo(indexed_sha=indexed_sha)
    pgdb.add_job(repo, kind)
    gh.files["x.py"] = "x = 1\n"
    pgdb.run(worker.process_one)
    assert gh.tree_calls == 1 and gh.compare_urls == []
    assert pgdb.query("select status from index_jobs")[0]["status"] == "done"


def test_compare_that_is_not_found_reindexes_the_whole_repo(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    pgdb.add_job(repo)
    gh.compare_status = 404
    gh.files["x.py"] = "x = 1\n"
    pgdb.run(worker.process_one)
    assert len(gh.compare_urls) == 1 and gh.tree_calls == 1


def test_diverged_history_reindexes_fully_and_drops_files_of_the_discarded_side(pg, embed, store, gh):
    from tests.test_indexing_integration import paths

    repo = pgdb.add_repo()
    pgdb.add_job(repo)
    gh.files = {"keep.py": "keep = 1\n", "discarded.py": "gone = 1\n"}
    pgdb.run(worker.process_one)
    assert [p for p, _ in paths("me/demo")] == ["discarded.py", "keep.py"]

    gh.files = {"keep.py": "keep = 1\n", "new.py": "new = 1\n"}
    gh.head, gh.compare_state = "n" * 40, "diverged"
    gh.changes = [{"status": "added", "filename": "new.py", "sha": "blob-new.py"}]
    pgdb.add_job(repo)
    pgdb.run(worker.process_one)
    assert gh.tree_calls == 2 and len(gh.compare_urls) == 1
    assert [p for p, _ in paths("me/demo")] == ["keep.py", "new.py"]
    assert pgdb.query("select indexed_sha from repos")[0]["indexed_sha"] == "n" * 40


def test_head_behind_the_index_reindexes_fully(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    pgdb.add_job(repo)
    gh.compare_state = "behind"
    gh.files["x.py"] = "x = 1\n"
    pgdb.run(worker.process_one)
    assert gh.tree_calls == 1


def test_job_indexes_the_head_github_reports_not_the_commit_the_push_named(app, embed, store, gh):
    pgdb.add_repo(indexed_sha=BEFORE)
    gh.add("zebra.py", "def zebra_crossing():\n    return 'unique zebra token'\n")
    assert push(app, after=BEFORE).json()["queued"] is True
    pgdb.run(worker.process_one)
    assert gh.compare_urls[0].endswith(f"{BEFORE}...{HEAD}")
    assert pgdb.query("select indexed_sha from repos")[0]["indexed_sha"] == HEAD
    assert pgdb.query("select head_sha from index_jobs")[0]["head_sha"] == HEAD


def test_nothing_is_fetched_when_the_index_is_already_at_the_head(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=HEAD)
    pgdb.add_job(repo)
    pgdb.run(worker.process_one)
    assert gh.compare_urls == [] and gh.tree_calls == 0
    assert pgdb.query("select status, files_changed from index_jobs")[0] == {"status": "done", "files_changed": 0}


def test_truncated_tree_fails_the_job_at_once_with_a_clear_message(pg, embed, store, gh):
    repo = pgdb.add_repo()
    job = pgdb.add_job(repo, "full")
    gh.truncated = True
    pgdb.run(worker.process_one)
    row = pgdb.query("select * from index_jobs where id = %s", (job,))[0]
    assert (row["status"], row["attempts"]) == ("failed", 1) and "too large" in row["error"]
    repo_row = pgdb.query("select status, last_error from repos")[0]
    assert repo_row["status"] == "failed" and "too large" in repo_row["last_error"]


def test_ordinary_push_uses_compare_and_not_the_tree(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    job = pgdb.add_job(repo)
    gh.add("x.py", "x = 1\n")
    pgdb.run(worker.process_one)
    assert gh.tree_calls == 0
    row = pgdb.query("select * from index_jobs where id = %s", (job,))[0]
    assert (row["status"], row["files_changed"], row["chunks_upserted"]) == ("done", 1, 1)
    assert row["finished_at"] is not None
    repo_row = pgdb.query("select * from repos")[0]
    assert (repo_row["status"], repo_row["indexed_sha"], repo_row["last_error"]) == ("ok", HEAD, None)


def test_include_paths_of_the_repo_are_applied(pg, embed, store, gh):
    repo = pgdb.add_repo(include=["backend/data/"])
    pgdb.add_job(repo)
    gh.add("backend/data/resume.md", "# Resume\n")
    gh.add("src/other.py", "x = 1\n")
    pgdb.run(worker.process_one)
    from tests.test_indexing_integration import paths

    assert [p for p, _ in paths("me/demo")] == ["backend/data/resume.md"]


def test_provenance_of_the_repo_is_passed_to_the_indexer(pg, embed, store, gh):
    from src.vectordb import vector_store

    repo = pgdb.add_repo()
    pgdb.query("update repos set third_party_paths = %s, own_work = true where id = %s", (["clone/"], repo))
    pgdb.add_job(repo)
    gh.add("clone/page.html", "<p>hi</p>\n")
    gh.add("mine.py", "x = 1\n")
    pgdb.run(worker.process_one)
    assert vector_store.stored_file("me/demo", "clone/page.html")["origin"] == "third_party"
    assert vector_store.stored_file("me/demo", "mine.py")["origin"] == "own"


# worker: failure


def test_crash_after_some_chunks_requeues_and_a_rerun_gives_the_same_index(pg, embed, store, gh, monkeypatch):
    from tests.test_indexing_integration import paths, point_ids

    repo = pgdb.add_repo(indexed_sha=BEFORE)
    job = pgdb.add_job(repo)
    gh.add("a.py", "a = 1\n")
    gh.add("b.py", "b = 2\n")
    real = worker.apply_changes

    async def crash_after_first(name, sha, changes, *rules):
        await real(name, sha, changes[:1], *rules)
        raise RuntimeError("worker died")

    monkeypatch.setattr(worker, "apply_changes", crash_after_first)
    pgdb.run(worker.process_one)
    row = pgdb.query("select * from index_jobs where id = %s", (job,))[0]
    assert row["status"] == "queued" and row["attempts"] == 1 and "worker died" in row["error"]
    assert row["run_after"] > datetime.now(timezone.utc)
    assert [p for p, _ in paths("me/demo")] == ["a.py"]
    assert pgdb.query("select status from repos")[0]["status"] == "indexing"

    monkeypatch.setattr(worker, "apply_changes", real)
    pgdb.query("update index_jobs set run_after = now() where id = %s", (job,))
    pgdb.run(worker.process_one)
    assert [p for p, _ in paths("me/demo")] == ["a.py", "b.py"]
    ids = point_ids()
    assert pgdb.query("select status, attempts from index_jobs")[0] == {"status": "done", "attempts": 2}

    pgdb.add_job(repo)
    pgdb.run(worker.process_one)
    assert point_ids() == ids


def test_a_retry_after_a_partial_write_indexes_everything_again(pg, embed, store, gh, monkeypatch):
    from src.vectordb import vector_store

    repo = pgdb.add_repo()
    gh.files["f.py"] = "def base():\n    pass\n"
    job = pgdb.add_job(repo)
    pgdb.run(worker.process_one)

    pgdb.add_job(repo)
    gh.head = "1" * 40
    gh.add("f.py", "def changed():\n    pass\n", "modified")
    real = worker.apply_changes

    async def write_then_crash(name, sha, changes, *rules):
        await real(name, sha, changes, *rules)
        raise RuntimeError("worker died")

    monkeypatch.setattr(worker, "apply_changes", write_then_crash)
    pgdb.run(worker.process_one)
    assert "changed" in vector_store.stored_file("me/demo", "f.py")["text"]

    gh.head = "2" * 40
    gh.files["f.py"] = "def base():\n    pass\n"
    gh.changes = []
    monkeypatch.setattr(worker, "apply_changes", real)
    pgdb.query("update index_jobs set run_after = now() where status = 'queued'")
    pgdb.run(worker.process_one)
    assert "base" in vector_store.stored_file("me/demo", "f.py")["text"]
    assert job and pgdb.query("select attempts from index_jobs order by id desc limit 1")[0]["attempts"] == 2


def test_a_failure_after_the_repo_was_disabled_removes_its_points(pg, embed, store, gh, monkeypatch):
    from src.vectordb import vector_store

    repo = pgdb.add_repo(indexed_sha=BEFORE)
    pgdb.add_job(repo)
    gh.add("a.py", "a = 1\n")
    real = worker.apply_changes

    async def write_disable_crash(name, sha, changes, *rules):
        await real(name, sha, changes, *rules)
        pgdb.query("update repos set enabled = false where id = %s", (repo,))
        raise RuntimeError("worker died")

    monkeypatch.setattr(worker, "apply_changes", write_disable_crash)
    pgdb.run(worker.process_one)
    assert vector_store.repo_payloads("me/demo") == []
    job = pgdb.query("select status, error from index_jobs")[0]
    assert (job["status"], job["error"]) == ("failed", "repo disabled")
    assert pgdb.query("select status from repos where id = %s", (repo,))[0]["status"] != "failed"


def test_backoff_doubles_with_each_attempt(pg, embed, store, gh):
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    job = pgdb.add_job(repo)
    gh.compare_status = gh.tree_status = 500
    delays = []
    for _ in range(3):
        pgdb.run(worker.process_one)
        delays.append(
            pgdb.query("select extract(epoch from run_after - now()) as s from index_jobs where id = %s", (job,))[0][
                "s"
            ]
        )
        pgdb.query("update index_jobs set run_after = now() where id = %s", (job,))
    assert [round(float(d) / 30) for d in delays] == [1, 2, 4]


def test_github_rate_limit_waits_until_the_reset_time(pg, embed, store, gh, monkeypatch):
    from src.indexing import github

    repo = pgdb.add_repo(indexed_sha=BEFORE)
    job = pgdb.add_job(repo)
    reset_at = int(datetime.now(timezone.utc).timestamp()) + 3600

    async def limited(*args):
        raise github.GitHubRateLimited(reset_at)

    monkeypatch.setattr(github, "compare", limited)
    pgdb.run(worker.process_one)
    wait = pgdb.query("select extract(epoch from run_after - now()) as s from index_jobs where id = %s", (job,))[0]["s"]
    assert 3500 < float(wait) <= 3600


def test_exhausted_attempts_fail_the_job_and_the_repo_and_show_in_status(app, embed, store, gh, monkeypatch):
    monkeypatch.setattr(settings, "index_max_attempts", 2)
    repo = pgdb.add_repo(indexed_sha=BEFORE)
    job = pgdb.add_job(repo)
    gh.compare_status = gh.tree_status = 500
    for _ in range(2):
        pgdb.run(worker.process_one)
        pgdb.query("update index_jobs set run_after = now() where id = %s and status = 'queued'", (job,))
    row = pgdb.query("select * from index_jobs where id = %s", (job,))[0]
    assert (row["status"], row["attempts"]) == ("failed", 2)

    body = app.get("/v1/index/status").json()
    assert body["jobs"] == {"queued": 0, "running": 0, "failed": 1}
    [entry] = body["repos"]
    assert entry["full_name"] == "me/demo" and entry["status"] == "failed" and "last_error" not in entry
    assert pgdb.run(worker.process_one) is False


def test_stuck_running_job_is_requeued_after_fifteen_minutes(pg):
    repo = pgdb.add_repo()
    stuck, fresh = pgdb.add_job(repo), pgdb.add_job(pgdb.add_repo("me/two"))
    pgdb.query(
        "update index_jobs set status = 'running', locked_at = now() - interval '16 minutes' where id = %s", (stuck,)
    )
    pgdb.query(
        "update index_jobs set status = 'running', locked_at = now() - interval '5 minutes' where id = %s", (fresh,)
    )

    async def go(pool):
        async with pool.connection() as conn:
            return await jobs.requeue_stuck(conn, worker.STUCK_AFTER_MIN, 5)

    assert pgdb.run(go) == 1
    statuses = {r["id"]: r["status"] for r in pgdb.query("select id, status from index_jobs")}
    assert statuses == {stuck: "queued", fresh: "running"}


def test_requeued_stuck_job_puts_its_repo_back_to_pending(pg):
    stuck_repo, fresh_repo = pgdb.add_repo(), pgdb.add_repo("me/two")
    stuck, fresh = pgdb.add_job(stuck_repo), pgdb.add_job(fresh_repo)
    pgdb.query("update repos set status = 'indexing'")
    pgdb.query(
        "update index_jobs set status = 'running', locked_at = now() - interval '16 minutes' where id = %s", (stuck,)
    )
    pgdb.query("update index_jobs set status = 'running', locked_at = now() where id = %s", (fresh,))

    async def go(pool):
        async with pool.connection() as conn:
            return await jobs.requeue_stuck(conn, worker.STUCK_AFTER_MIN, 5)

    pgdb.run(go)
    statuses = {r["full_name"]: r["status"] for r in pgdb.query("select full_name, status from repos")}
    assert statuses == {"me/demo": "pending", "me/two": "indexing"}


def _failures() -> float:
    return REGISTRY.get_sample_value("diablo_index_jobs_total", {"status": "failed"}) or 0


def _retries() -> float:
    return REGISTRY.get_sample_value("diablo_index_jobs_total", {"status": "retry"}) or 0


def _running_job(attempts: int) -> tuple[int, dict]:
    repo_id = pgdb.add_repo()
    job_id = pgdb.add_job(repo_id)
    pgdb.query("update index_jobs set status = 'running', attempts = %s where id = %s", (attempts, job_id))
    return job_id, pgdb.query("select * from repos where id = %s", (repo_id,))[0]


def test_failed_counter_only_counts_a_job_this_worker_still_held(pg):
    job_id, repo = _running_job(settings.index_max_attempts)
    stale = {"id": job_id, "attempts": settings.index_max_attempts - 1}
    held = {"id": job_id, "attempts": settings.index_max_attempts}
    before = _failures()

    pgdb.run(lambda pool: worker._fail(pool, stale, repo, RuntimeError("late")))
    assert _failures() == before
    assert pgdb.query("select status from index_jobs")[0]["status"] == "running"

    pgdb.run(lambda pool: worker._fail(pool, held, repo, RuntimeError("real")))
    assert _failures() == before + 1
    assert pgdb.query("select status from index_jobs")[0]["status"] == "failed"


def test_retry_counter_only_counts_a_requeue_that_matched(pg):
    job_id, repo = _running_job(2)
    before = _retries()

    pgdb.run(lambda pool: worker._fail(pool, {"id": job_id, "attempts": 1}, repo, RuntimeError("late")))
    assert _retries() == before and pgdb.query("select status from index_jobs")[0]["status"] == "running"

    pgdb.run(lambda pool: worker._fail(pool, {"id": job_id, "attempts": 2}, repo, RuntimeError("real")))
    assert _retries() == before + 1 and pgdb.query("select status from index_jobs")[0]["status"] == "queued"


def test_requeue_says_whether_it_matched(pg):
    job_id, _ = _running_job(2)

    async def go(pool):
        async with pool.connection() as conn:
            stale = await jobs.requeue(conn, {"id": job_id, "attempts": 1}, "x", None, 0)
            held = await jobs.requeue(conn, {"id": job_id, "attempts": 2}, "x", None, 0)
            return stale, held

    assert pgdb.run(go) == (False, True)


def test_cleanup_deletes_old_traces_and_events_only(pg):
    pgdb.query(
        "insert into traces (request_id, channel, stages, chunks, created_at) values "
        "('old', 'web', '[]', '[]', now() - interval '31 days'), ('new', 'web', '[]', '[]', now())"
    )
    pgdb.query(
        "insert into webhook_events (delivery_id, event, received_at) values "
        "('old', 'push', now() - interval '31 days'), ('new', 'push', now())"
    )
    pgdb.run(worker._cleanup)
    assert [r["request_id"] for r in pgdb.query("select request_id from traces")] == ["new"]
    assert [r["delivery_id"] for r in pgdb.query("select delivery_id from webhook_events")] == ["new"]


def test_the_loop_survives_an_error_and_cancels_cleanly(pg, monkeypatch):
    calls = []
    third_call = asyncio.Event()

    async def broken(pool):
        calls.append(1)
        if len(calls) == 3:
            third_call.set()
        raise RuntimeError("boom")

    async def no_discovery(pool):
        return 0

    monkeypatch.setattr(worker, "process_one", broken)
    monkeypatch.setattr(worker, "discover_repos", no_discovery)
    monkeypatch.setattr(settings, "worker_poll_s", 0.01)

    async def go(pool):
        task = asyncio.create_task(worker.run_forever(pool))
        # The time limit only ends a hung test; a slow machine just takes longer to get here.
        await asyncio.wait_for(third_call.wait(), 30)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    pgdb.run(go)
    assert len(calls) > 2


def test_stuck_job_on_its_last_attempt_fails_instead_of_looping(pg):
    repo = pgdb.add_repo()
    job = pgdb.add_job(repo)
    pgdb.query(
        "update index_jobs set status = 'running', attempts = 5, locked_at = now() - interval '16 minutes' "
        "where id = %s",
        (job,),
    )

    async def go(pool):
        async with pool.connection() as conn:
            return await jobs.requeue_stuck(conn, worker.STUCK_AFTER_MIN, 5)

    assert pgdb.run(go) == 1
    assert pgdb.query("select status from index_jobs")[0]["status"] == "failed"
    assert pgdb.query("select status from repos")[0]["status"] == "failed"


def test_a_worker_that_lost_its_job_cannot_finish_it(pg):
    repo = pgdb.add_repo()
    job_id = pgdb.add_job(repo)
    pgdb.query("update index_jobs set status = 'running', attempts = 2 where id = %s", (job_id,))
    stale = {"id": job_id, "attempts": 1}

    async def go(pool):
        async with pool.connection() as conn:
            return await jobs.finish(conn, stale, HEAD, 1, 1, 0)

    assert pgdb.run(go) is None
    assert pgdb.query("select status from index_jobs")[0]["status"] == "running"


def test_stopping_the_worker_mid_job_puts_the_job_back(pg, monkeypatch):
    pgdb.add_repo()
    pgdb.add_job(pgdb.query("select id from repos")[0]["id"])

    async def slow(job, repo):
        await asyncio.sleep(10)

    monkeypatch.setattr(worker, "_run", slow)

    async def go(pool):
        task = asyncio.create_task(worker.process_one(pool))
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    pgdb.run(go)
    assert pgdb.query("select status from index_jobs")[0]["status"] == "queued"


# sweep


def _sweep():
    return pgdb.run(worker.reconcile), [
        (r["full_name"], r["kind"])
        for r in pgdb.query(
            "select r.full_name, j.kind from index_jobs j join repos r on r.id = j.repo_id order by j.id"
        )
    ]


def _github_lists(monkeypatch, pushed: dict[str, str | None]):
    from src.indexing import github

    calls = []

    async def owner_repos(owner):
        calls.append(owner)
        return {name.lower(): {"description": None, "fork": False, "pushed_at": at} for name, at in pushed.items()}

    monkeypatch.setattr(github, "owner_repos", owner_repos)
    monkeypatch.setattr(github, "is_public", _public)  # a repo missing from the list is asked about
    return calls


def _indexed(name, at, sha=BEFORE):
    repo = pgdb.add_repo(name, indexed_sha=sha)
    pgdb.query("update repos set indexed_at = %s where id = %s", (at, repo))
    return repo


def test_sweep_queues_a_job_for_a_repo_pushed_after_it_was_indexed(pg, monkeypatch):
    _indexed("me/behind", "2026-03-01T00:00:00Z")
    _indexed("me/current", "2026-03-10T00:00:00Z")
    pgdb.add_repo("me/off", enabled=False)
    _github_lists(monkeypatch, {"me/behind": "2026-03-02T00:00:00Z", "me/current": "2026-03-09T00:00:00Z"})
    assert _sweep() == (1, [("me/behind", "sweep")])
    assert pgdb.run(worker.reconcile) == 0


def test_sweep_queues_a_repo_that_was_never_indexed(pg, monkeypatch):
    pgdb.add_repo("me/never")
    _github_lists(monkeypatch, {})
    assert _sweep() == (1, [("me/never", "sweep")])


def test_sweep_queues_nothing_when_everything_is_up_to_date(pg, monkeypatch):
    _indexed("me/a", "2026-03-10T00:00:00Z")
    _github_lists(monkeypatch, {"me/a": "2026-03-10T00:00:00Z"})
    assert _sweep() == (0, [])


def test_sweep_is_not_stopped_by_a_running_job_but_is_by_a_queued_one(pg, monkeypatch):
    running = _indexed("me/running", "2026-03-01T00:00:00Z")
    queued = _indexed("me/queued", "2026-03-01T00:00:00Z")
    pgdb.query("update index_jobs set status = 'running' where id = %s", (pgdb.add_job(running),))
    pgdb.add_job(queued)
    _github_lists(monkeypatch, {"me/running": "2026-03-02T00:00:00Z", "me/queued": "2026-03-02T00:00:00Z"})
    assert _sweep()[0] == 1
    assert [
        r["kind"] for r in pgdb.query("select kind from index_jobs where repo_id = %s order by id", (running,))
    ] == [
        "push",
        "sweep",
    ]


def test_sweep_asks_github_once_for_all_the_repos_of_an_owner(pg, monkeypatch):
    for name in ("me/a", "me/b", "me/c"):
        _indexed(name, "2026-03-01T00:00:00Z")
    calls = _github_lists(monkeypatch, {n: "2026-03-02T00:00:00Z" for n in ("me/a", "me/b", "me/c")})
    assert _sweep()[0] == 3
    assert calls == ["me"]


@pytest.mark.parametrize("error", ["rate", "network"])
def test_sweep_logs_one_warning_and_queues_nothing_when_github_fails(pg, monkeypatch, caplog, error):
    from src.indexing import github

    pgdb.add_repo("me/never")

    async def owner_repos(owner):
        raise github.GitHubRateLimited(1900000000) if error == "rate" else httpx.ConnectError("down")

    monkeypatch.setattr(github, "owner_repos", owner_repos)
    assert pgdb.run(worker.reconcile) == 0
    assert pgdb.query("select * from index_jobs") == []
    assert sum("reconcile skipped" in r.message for r in caplog.records if r.levelname == "WARNING") == 1


def test_a_job_that_finds_nothing_new_still_moves_indexed_at_forward(pg, embed, store, gh):
    repo = _indexed("me/demo", "2026-03-01T00:00:00Z", sha=HEAD)
    pgdb.add_job(repo, "sweep")
    pgdb.run(worker.process_one)
    assert pgdb.query("select indexed_at from repos")[0]["indexed_at"] > datetime(2026, 4, 1, tzinfo=timezone.utc)


def test_the_loop_runs_the_sweep_at_start_up(pg, gh, monkeypatch):
    pgdb.add_repo()
    monkeypatch.setattr(settings, "worker_poll_s", 0.01)

    async def go(pool):
        task = asyncio.create_task(worker.run_forever(pool))
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    monkeypatch.setattr(worker, "process_one", lambda pool: asyncio.sleep(0, False))
    pgdb.run(go)
    assert [r["kind"] for r in pgdb.query("select kind from index_jobs")] == ["sweep"]


# end to end


def test_signed_push_is_indexed_and_found_with_the_new_sha(app, embed, store, gh):
    pgdb.add_repo()
    gh.add("zebra.py", "def zebra_crossing():\n    return 'unique zebra token'\n")
    assert push(app).json()["queued"] is True
    assert pgdb.run(worker.process_one) is True

    chunk = next(c for c in retriever.retrieve("unique zebra token", strategy="hybrid") if c.path)
    assert chunk.path == "zebra.py" and chunk.sha == HEAD
    assert f"/blob/{HEAD}/zebra.py#L1-L2" in chunk.url


# admin


def test_admin_rejects_a_wrong_or_missing_key(app):
    for headers in ({}, {"X-Admin-Key": "nope"}):
        assert app.get("/admin/jobs", headers=headers).status_code == 401
        assert app.post("/admin/reindex", json={"repo": "me/demo"}, headers=headers).status_code == 401


def test_admin_is_404_without_an_admin_key(app, monkeypatch):
    monkeypatch.setattr(settings, "admin_key", "")
    assert app.get("/admin/jobs", headers={"X-Admin-Key": ""}).status_code == 404
    assert app.post("/admin/repos", json={"full_name": "me/demo"}).status_code == 404


ADMIN = {"X-Admin-Key": ADMIN_KEY}


def test_admin_adds_and_updates_a_repo(app, store):
    resp = app.post("/admin/repos", json={"full_name": "me/new", "include_paths": ["docs/"]}, headers=ADMIN)
    assert resp.json() == {"full_name": "me/new", "enabled": True, "include_paths": ["docs/"]}
    again = app.post("/admin/repos", json={"full_name": "me/new", "enabled": False}, headers=ADMIN)
    assert again.json()["enabled"] is False and again.json()["include_paths"] is None


def test_disabling_a_repo_removes_its_points_and_its_indexed_sha(app, embed, store, gh):
    from src.vectordb import vector_store

    repo = pgdb.add_repo()
    pgdb.add_job(repo)
    pgdb.add_job(pgdb.add_repo("me/other"))
    gh.add("a.py", "a = 1\n")
    pgdb.run(worker.process_one)
    pgdb.run(worker.process_one)
    assert vector_store.stored_file("me/demo", "") is not None
    assert pgdb.query("select indexed_sha from repos where id = %s", (repo,))[0]["indexed_sha"] == HEAD

    app.post("/admin/repos", json={"full_name": "me/demo", "enabled": False}, headers=ADMIN)
    assert vector_store.repo_payloads("me/demo") == []
    assert vector_store.repo_payloads("me/other") != []
    row = pgdb.query("select indexed_sha, status from repos where id = %s", (repo,))[0]
    assert row == {"indexed_sha": None, "status": "pending"}

    app.post("/admin/repos", json={"full_name": "me/demo", "enabled": True}, headers=ADMIN)
    pgdb.add_job(repo)
    pgdb.run(worker.process_one)
    assert gh.tree_calls == 3 and vector_store.repo_payloads("me/demo") != []


def test_a_webhook_with_a_differently_cased_name_finds_the_repo_and_upsert_keeps_one_row(app, store):
    pgdb.add_repo("Me/Demo")
    assert push(app, repo="me/demo").status_code == 200
    assert pgdb.query("select count(*) as n from index_jobs")[0]["n"] == 1
    app.post("/admin/repos", json={"full_name": "me/demo", "include_paths": ["docs/"]}, headers=ADMIN)
    rows = pgdb.query("select full_name, include_paths from repos")
    assert rows == [{"full_name": "Me/Demo", "include_paths": ["docs/"]}]


def _queued_kinds():
    return [r["kind"] for r in pgdb.query("select kind from index_jobs where status = 'queued'")]


def test_disabling_a_repo_marks_its_queued_jobs_done_and_none_is_claimed(app, store):
    repo = pgdb.add_repo()
    other = pgdb.add_repo("me/other")
    pgdb.add_job(repo)
    pgdb.add_job(other)
    app.post("/admin/repos", json={"full_name": "me/demo", "enabled": False}, headers=ADMIN)
    row = pgdb.query("select status, error from index_jobs where repo_id = %s", (repo,))[0]
    assert row == {"status": "done", "error": "repo disabled"}
    assert pgdb.query("select status from index_jobs where repo_id = %s", (other,))[0]["status"] == "queued"


def test_a_queued_job_of_a_disabled_repo_is_never_claimed(pg):
    repo = pgdb.add_repo(enabled=False)
    pgdb.add_job(repo)
    assert pgdb.run(worker._claim) is None


def test_a_job_that_finishes_after_its_repo_was_disabled_leaves_no_index(app, embed, store, gh, monkeypatch):
    from src.vectordb import vector_store

    repo = pgdb.add_repo()
    pgdb.add_job(repo)
    gh.add("a.py", "a = 1\n")
    real = worker._run

    async def disable_then_run(job, row):
        app.post("/admin/repos", json={"full_name": "me/demo", "enabled": False}, headers=ADMIN)
        return await real(job, row)

    monkeypatch.setattr(worker, "_run", disable_then_run)
    pgdb.run(worker.process_one)
    assert vector_store.repo_payloads("me/demo") == []
    assert pgdb.query("select indexed_sha, status from repos")[0] == {"indexed_sha": None, "status": "pending"}


def test_enabling_a_repo_queues_one_full_job(app):
    pgdb.add_repo(enabled=False)
    body = {"full_name": "me/demo", "enabled": True}
    app.post("/admin/repos", json=body, headers=ADMIN)
    app.post("/admin/repos", json=body, headers=ADMIN)
    assert _queued_kinds() == ["full"]


def test_changing_the_rules_of_a_repo_queues_one_full_job(app):
    pgdb.add_repo()
    same = {"full_name": "me/demo"}
    app.post("/admin/repos", json=same, headers=ADMIN)
    assert _queued_kinds() == []
    app.post("/admin/repos", json={**same, "include_paths": ["docs/"]}, headers=ADMIN)
    app.post("/admin/repos", json={**same, "include_paths": ["docs/"], "own_work": True}, headers=ADMIN)
    assert _queued_kinds() == ["full"]
    pgdb.query("update index_jobs set status = 'done'")
    app.post(
        "/admin/repos",
        json={**same, "include_paths": ["docs/"], "own_work": True, "third_party_paths": ["x/"]},
        headers=ADMIN,
    )
    assert _queued_kinds() == ["full"]


def test_a_rule_change_turns_a_queued_push_job_into_a_full_run(app):
    repo = pgdb.add_repo()
    pgdb.add_job(repo)
    app.post("/admin/repos", json={"full_name": "me/demo", "own_work": True}, headers=ADMIN)
    assert sorted(_queued_kinds()) == ["full", "push"]


def test_admin_stores_provenance_of_a_repo(app, gh):
    body = {"full_name": "me/new", "third_party_paths": ["clone/"], "own_work": True}
    assert app.post("/admin/repos", json=body, headers=ADMIN).status_code == 200
    row = pgdb.query("select third_party_paths, own_work from repos")[0]
    assert row == {"third_party_paths": ["clone/"], "own_work": True}
    assert len(pgdb.query("select * from repos")) == 1


def test_admin_rejects_a_repo_name_that_is_not_owner_slash_name(app):
    assert app.post("/admin/repos", json={"full_name": "../x"}, headers=ADMIN).status_code == 422


def test_admin_reindex_queues_a_full_job(app):
    pgdb.add_repo()
    assert app.post("/admin/reindex", json={"repo": "me/missing"}, headers=ADMIN).status_code == 404
    job = app.post("/admin/reindex", json={"repo": "me/demo"}, headers=ADMIN).json()["job_id"]
    row = pgdb.query("select * from index_jobs where id = %s", (job,))[0]
    assert (row["kind"], row["head_sha"], row["status"]) == ("full", None, "queued")


def test_admin_queues_nothing_for_a_repo_that_is_switched_off(app):
    """Only jobs of enabled repos run, so such a job would wait for ever and show as queued on the status page."""
    repo = pgdb.add_repo(enabled=False)
    assert app.post("/admin/reindex", json={"repo": "me/demo"}, headers=ADMIN).status_code == 409
    failed = pgdb.add_job(repo)
    pgdb.query("update index_jobs set status = 'failed' where id = %s", (failed,))
    assert app.post(f"/admin/jobs/{failed}/retry", headers=ADMIN).status_code == 409
    assert [j["status"] for j in pgdb.query("select status from index_jobs")] == ["failed"]


def test_admin_lists_failed_jobs_and_retries_them(app):
    repo = pgdb.add_repo()
    bad, ok = pgdb.add_job(repo), pgdb.add_job(repo)
    pgdb.query("update index_jobs set status = 'failed', attempts = 5, error = 'x' where id = %s", (bad,))
    listed = app.get("/admin/jobs?status=failed", headers=ADMIN).json()
    assert [j["id"] for j in listed] == [bad] and listed[0]["repo"] == "me/demo" and listed[0]["attempts"] == 5
    assert len(app.get("/admin/jobs", headers=ADMIN).json()) == 2

    assert app.post(f"/admin/jobs/{ok}/retry", headers=ADMIN).status_code == 409
    assert app.post(f"/admin/jobs/{bad}/retry", headers=ADMIN).status_code == 200
    row = pgdb.query("select status, attempts, error from index_jobs where id = %s", (bad,))[0]
    assert row == {"status": "queued", "attempts": 0, "error": None}


def test_admin_retries_a_failed_job_even_when_a_newer_index_exists(app):
    repo = pgdb.add_repo()
    old = pgdb.add_job(repo)
    pgdb.query("update index_jobs set status = 'failed', created_at = now() - interval '1 hour' where id = %s", (old,))
    pgdb.query("update repos set indexed_sha = %s, indexed_at = now() where id = %s", ("c" * 40, repo))
    assert app.post(f"/admin/jobs/{old}/retry", headers=ADMIN).status_code == 200
    assert pgdb.query("select status from index_jobs")[0]["status"] == "queued"


# status


def test_status_with_no_data_has_nulls_not_zeros(app, monkeypatch):
    monkeypatch.setattr(status_service.vector_store, "repo_names", lambda: [])
    body = app.get("/v1/status").json()
    assert body["index"] == {
        "repos": 0,
        "last_indexed_at": None,
        "push_to_searchable_s": {"p50": None, "p95": None, "n": 0},
    }
    assert body["latency_ms"] == {
        "first_token": {"p50": None, "p95": None},
        "total": {"p50": None, "p95": None},
        "n": 0,
    }
    assert body["eval"] is None
    assert body["features"] == {"booking": True, "voice": False}
    assert body["providers"]["fallbacks_24h"] == 0
    assert body["providers"]["errors_24h"] == {"model_unavailable": 0, "model_busy": 0, "rate_limited": 0}


def test_status_computes_percentiles_from_real_rows(app):
    repo = pgdb.add_repo()
    for seconds in (10, 20, 30):
        job = pgdb.add_job(repo)
        pgdb.query(
            "update index_jobs set status = 'done', created_at = now() - make_interval(secs => %s), "
            "finished_at = now() where id = %s",
            (seconds, job),
        )
    merged = pgdb.add_job(repo)
    pgdb.query(
        "update index_jobs set status = 'done', error = 'merged into 1', created_at = now() - interval '1 hour', "
        "finished_at = now() where id = %s",
        (merged,),
    )
    for i, (channel, first, total, fallback) in enumerate(
        [("web", 100, 1000, False), ("web", 300, 3000, True), ("voice", 9000, 2000, False)]
    ):
        pgdb.query(
            "insert into traces (request_id, channel, stages, chunks, first_token_ms, total_ms, fallback) "
            "values (%s, %s, '[]', '[]', %s, %s, %s)",
            (f"r{i}", channel, first, total, fallback),
        )
    pgdb.query(
        "insert into traces (request_id, channel, stages, chunks, first_token_ms, total_ms) "
        "values ('old', 'web', '[]', '[]', 99999, 99999)"
    )
    pgdb.query("update traces set created_at = now() - interval '2 days' where request_id = 'old'")

    body = app.get("/v1/status").json()
    assert body["index"]["push_to_searchable_s"]["n"] == 3
    assert body["index"]["push_to_searchable_s"]["p50"] == pytest.approx(20, abs=0.5)
    assert body["latency_ms"]["first_token"] == {"p50": 200, "p95": 290}
    assert body["latency_ms"]["total"]["p50"] == 2000
    assert body["latency_ms"]["n"] == 3
    assert body["providers"]["fallbacks_24h"] == 1


def test_index_status_lists_repos_jobs_and_chunks(app, embed, store, gh):
    pgdb.add_repo()
    pgdb.add_repo("me/pending")
    gh.add("a.py", "a = 1\n")
    pgdb.add_job(1)
    pgdb.run(worker.process_one)
    body = app.get("/v1/index/status").json()
    by_name = {r["full_name"]: r for r in body["repos"]}
    assert by_name["me/demo"]["status"] == "ok" and by_name["me/demo"]["indexed_sha"] == HEAD
    assert by_name["me/demo"]["indexed_at"] is not None
    assert by_name["me/pending"] == {
        "full_name": "me/pending",
        "indexed_sha": None,
        "indexed_at": None,
        "status": "pending",
    }
    assert body["jobs"] == {"queued": 0, "running": 0, "failed": 0}
    assert body["chunks"] == 2


def test_eval_block_is_read_from_the_results_file(app, tmp_path, monkeypatch):
    result = {
        "git_sha": "abc",
        "git_dirty": False,
        "run_at": "2026-12-14T10:00:00Z",
        "k": 6,
        "holdout_n": 32,
        "holdout_hit_rate": 0.9,
        "holdout_mrr": 0.7,
        "code_read_n": 20,
        "code_read_hit_rate": 0.4,
        "extra": "ignored",
    }
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(result))
    monkeypatch.setattr(status_service, "EVAL_RESULT", path)
    expected = {k: v for k, v in result.items() if k != "extra"}
    assert app.get("/v1/status").json()["eval"] == expected


def test_migrations_apply_once_and_are_recorded(pg):
    from src.db.migrate import run_migrations

    async def go(pool):
        return await run_migrations(pool)

    assert pgdb.run(go) == []
    assert pgdb.query("select version from schema_migrations order by 1") == [
        {"version": "001_init"},
        {"version": "002_provenance"},
        {"version": "003_trace_error"},
        {"version": "004_index_to_head"},
        {"version": "005_trace_tools"},
    ]


# cli


def test_rebuild_loads_repos_yaml_queues_full_jobs_and_runs_them_with_now(pg, embed, store, gh, tmp_path, monkeypatch):
    from src.indexing import cli

    yaml_file = tmp_path / "repos.yaml"
    yaml_file.write_text(
        "repos:\n  - repo: me/one\n  - repo: me/two\n    include_paths: [docs/]\n"
        "    third_party_paths: [clone/]\n    own_work: true\n"
        "  - repo: me/off\n    enabled: false\n"
    )
    monkeypatch.setattr(cli, "REPOS_YAML", yaml_file)
    gh.files["docs/a.md"] = "# Doc\n"
    asyncio.run(cli.rebuild(now=True))

    repos = {r["full_name"]: r for r in pgdb.query("select * from repos")}
    assert set(repos) == {"me/one", "me/two", "me/off"}
    assert repos["me/two"]["include_paths"] == ["docs/"]
    assert repos["me/two"]["third_party_paths"] == ["clone/"] and repos["me/two"]["own_work"] is True
    assert repos["me/one"]["own_work"] is False
    jobs_ = pgdb.query(
        "select r.full_name, j.kind, j.head_sha, j.status from index_jobs j join repos r on r.id = j.repo_id order by 1"
    )
    assert jobs_ == [{"full_name": n, "kind": "full", "head_sha": HEAD, "status": "done"} for n in ("me/one", "me/two")]
    assert repos["me/off"]["status"] == "pending" and repos["me/one"]["indexed_sha"] == "h" * 40


def test_a_new_repo_or_a_changed_rule_in_repos_yaml_is_indexed(pg, tmp_path, monkeypatch):
    yaml_file = tmp_path / "repos.yaml"
    yaml_file.write_text(
        "repos:\n  - repo: Me/Changed\n    third_party_paths: [copied.sh]\n  - repo: me/new\n"
        "  - repo: me/same\n  - repo: me/off\n    own_work: true\n"
    )
    monkeypatch.setattr(worker, "REPOS_YAML", yaml_file)
    for name in ("me/changed", "me/same"):
        pgdb.add_repo(name, indexed_sha=BEFORE)
    pgdb.add_repo("me/off", enabled=False)
    pgdb.run(worker.apply_repo_list)
    pgdb.run(worker.apply_repo_list)

    queued = pgdb.query(
        "select r.full_name, r.third_party_paths, j.kind from index_jobs j join repos r on r.id = j.repo_id order by j.id"
    )
    assert queued == [
        {"full_name": "me/changed", "third_party_paths": ["copied.sh"], "kind": "full"},
        {"full_name": "me/new", "third_party_paths": None, "kind": "full"},
    ]
    assert pgdb.query("select enabled, own_work from repos where full_name = 'me/off'") == [
        {"enabled": False, "own_work": False}
    ]


def test_the_shipped_repos_yaml_lists_every_repo_once_and_limits_diablo():
    import yaml

    entries = yaml.safe_load((Path(__file__).parent.parent / "repos.yaml").read_text())["repos"]
    names = [e["repo"] for e in entries]
    assert len(names) == len(set(names)) == 31
    assert all(n.startswith("Raghavendra1729-cell/") for n in names)
    # The prompts and the eval questions must stay out of the index.
    only = {e["repo"]: e.get("include_paths") for e in entries}["Raghavendra1729-cell/Diablo"]
    assert only == ["backend/data/", "README.md", "docs/ARCHITECTURE.md"]
