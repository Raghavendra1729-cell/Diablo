import re
import zlib

DIM = 64


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class FakeEmbedder:
    """Bag of hashed words, so texts that share words are close to each other."""

    def __init__(self):
        self.dense_calls = 0
        self.texts_embedded = 0

    def embed_texts(self, texts):
        self.dense_calls += 1
        self.texts_embedded += len(texts)
        return [self._dense(t) for t in texts]

    def embed_texts_sparse(self, texts):
        return [self._sparse(t) for t in texts]

    def embed_query(self, query):
        return self._dense(query)

    def embed_query_sparse(self, query):
        return self._sparse(query)

    @staticmethod
    def _dense(text):
        vec = [0.0] * DIM
        for w in _words(text):
            vec[zlib.crc32(w.encode()) % DIM] += 1.0
        norm = sum(v * v for v in vec) ** 0.5 or 1.0
        return [v / norm for v in vec]

    @staticmethod
    def _sparse(text):
        counts: dict[int, float] = {}
        for w in _words(text):
            i = zlib.crc32(w.encode()) % 100000
            counts[i] = counts.get(i, 0.0) + 1.0
        indices = sorted(counts)
        return {"indices": indices, "values": [counts[i] for i in indices]}


def install(monkeypatch) -> FakeEmbedder:
    from src.embeddings import embedder

    fake = FakeEmbedder()
    for name in ("embed_texts", "embed_texts_sparse", "embed_query", "embed_query_sparse"):
        monkeypatch.setattr(embedder, name, getattr(fake, name))
    return fake


def github_facts(monkeypatch, date: str = "2026-03-21T10:00:00Z") -> dict:
    """Fakes the two GitHub calls the indexer makes besides tree and files. The returned dict is what
    owner_repos answers with: lowercase full name -> {"description", "fork"}."""
    from src.indexing import github

    repos: dict[str, dict] = {}

    async def owner_repos(owner):
        return repos

    async def commit(repo, ref):
        return ref, date

    async def repo_facts(repo):
        return {"description": None, "fork": False, "pushed_at": None}

    monkeypatch.setattr(github, "owner_repos", owner_repos)
    monkeypatch.setattr(github, "repo_facts", repo_facts)
    monkeypatch.setattr(github, "commit", commit)
    return repos
