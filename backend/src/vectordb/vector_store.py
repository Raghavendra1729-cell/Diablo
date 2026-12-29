import logging
import threading
import uuid

from qdrant_client import QdrantClient, models

from src.config import settings

logger = logging.getLogger(__name__)

_client: QdrantClient | None = None
_client_lock = threading.Lock()

UPSERT_BATCH_SIZE = 100
SCROLL_PAGE = 256
# The whole text of a source file sits on its file card so that an answer can show code without asking GitHub.
# It is not searched, and search results leave it out because they would carry whole files.
SOURCE = "source"
_WITHOUT_SOURCE = models.PayloadSelectorExclude(exclude=[SOURCE])


def get_client() -> QdrantClient:
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = QdrantClient(
                    url=settings.qdrant_url,
                    api_key=settings.qdrant_api_key or None,
                    timeout=30,
                )
    return _client


def chunk_id(repo: str, path: str, chunk_index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{repo}|{path}|{chunk_index}"))


def ensure_collection(dense_dim: int | None = None) -> None:
    """Creates the collection and its payload indexes if missing. Never deletes anything."""
    if dense_dim is None:
        from src.embeddings.embedder import dense_size

        dense_dim = dense_size()
    client = get_client()
    name = settings.collection
    if not client.collection_exists(name):
        logger.info("creating collection %s (dense size %d)", name, dense_dim)
        client.create_collection(
            collection_name=name,
            vectors_config={"dense": models.VectorParams(size=dense_dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={"sparse": models.SparseVectorParams()},
        )
    existing = client.get_collection(name).payload_schema
    for field in ("repo", "path", "kind", "origin"):
        if field not in existing:
            client.create_payload_index(name, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD)


def check_collection_ready() -> tuple[bool, int]:
    """Returns (collection exists, point count). Raises if Qdrant does not answer."""
    client = get_client()
    if not client.collection_exists(settings.collection):
        return False, 0
    return True, client.get_collection(settings.collection).points_count or 0


def upsert(points: list[models.PointStruct]) -> None:
    client = get_client()
    for start in range(0, len(points), UPSERT_BATCH_SIZE):
        client.upsert(settings.collection, points=points[start : start + UPSERT_BATCH_SIZE])


def _file_filter(repo: str, path: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(key="repo", match=models.MatchValue(value=repo)),
            models.FieldCondition(key="path", match=models.MatchValue(value=path)),
        ]
    )


def delete_by_file(repo: str, path: str) -> int:
    client = get_client()
    flt = _file_filter(repo, path)
    found = client.count(settings.collection, count_filter=flt, exact=True).count
    if found:
        client.delete(settings.collection, points_selector=models.FilterSelector(filter=flt))
    return found


def delete_file_tail(repo: str, path: str, keep: int) -> int:
    """Deletes the chunks of a file from chunk number `keep` on."""
    flt = _file_filter(repo, path)
    flt.must.append(models.FieldCondition(key="chunk_index", range=models.Range(gte=keep)))
    client = get_client()
    found = client.count(settings.collection, count_filter=flt, exact=True).count
    if found:
        client.delete(settings.collection, points_selector=models.FilterSelector(filter=flt))
    return found


def _paths_of_repo(repo: str) -> dict[str, int]:
    """Number of stored points for each path of the repo."""
    flt = models.Filter(must=[models.FieldCondition(key="repo", match=models.MatchValue(value=repo))])
    counts: dict[str, int] = {}
    offset = None
    while True:
        points, offset = get_client().scroll(
            settings.collection,
            scroll_filter=flt,
            limit=SCROLL_PAGE,
            with_payload=["path"],
            with_vectors=False,
            offset=offset,
        )
        for p in points:
            counts[p.payload["path"]] = counts.get(p.payload["path"], 0) + 1
        if offset is None:
            return counts


def delete_repo(repo: str) -> int:
    if not get_client().collection_exists(settings.collection):
        return 0
    flt = models.Filter(must=[models.FieldCondition(key="repo", match=models.MatchValue(value=repo))])
    found = get_client().count(settings.collection, count_filter=flt, exact=True).count
    get_client().delete(settings.collection, points_selector=models.FilterSelector(filter=flt))
    return found


def delete_repo_except(repo: str, keep_paths: set[str]) -> int:
    stale = [path for path in _paths_of_repo(repo) if path and path not in keep_paths]
    deleted = 0
    for start in range(0, len(stale), 100):
        batch = stale[start : start + 100]
        flt = models.Filter(
            must=[
                models.FieldCondition(key="repo", match=models.MatchValue(value=repo)),
                models.FieldCondition(key="path", match=models.MatchAny(any=batch)),
            ]
        )
        deleted += get_client().count(settings.collection, count_filter=flt, exact=True).count
        get_client().delete(settings.collection, points_selector=models.FilterSelector(filter=flt))
    return deleted


def stored_file(repo: str, path: str) -> dict | None:
    """Payload of the first chunk of a file, or None if the file is not stored."""
    found = get_client().retrieve(settings.collection, ids=[chunk_id(repo, path, 0)], with_payload=True)
    return found[0].payload if found else None


def repo_payloads(repo: str) -> list[dict]:
    """Payloads of all the points of a repo, without their text."""
    flt = models.Filter(must=[models.FieldCondition(key="repo", match=models.MatchValue(value=repo))])
    return _payloads(flt, ["path", "kind", "origin", "language", "size", "dependencies"])


def _payloads(flt: models.Filter, fields: list[str]) -> list[dict]:
    payloads: list[dict] = []
    offset = None
    while True:
        points, offset = get_client().scroll(
            settings.collection,
            scroll_filter=flt,
            limit=SCROLL_PAGE,
            with_payload=fields,
            with_vectors=False,
            offset=offset,
        )
        payloads += [p.payload for p in points]
        if offset is None:
            return payloads


def stored_source(repo: str, path: str, sha: str) -> str | None:
    """The text kept with a file card, if the card is of this commit."""
    found = stored_file(repo, path)
    return found.get(SOURCE) if found and found["sha"] == sha else None


def keep_source(repo: str, path: str, sha: str, text: str) -> None:
    """Adds the text to a file card. The filter makes it do nothing if a push has replaced the card since."""
    flt = _file_filter(repo, path)
    flt.must.append(models.FieldCondition(key="sha", match=models.MatchValue(value=sha)))
    flt.must.append(models.FieldCondition(key="kind", match=models.MatchValue(value="file_card")))
    get_client().set_payload(settings.collection, payload={SOURCE: text}, points=flt)


def cards_without_source() -> list[dict]:
    if not get_client().collection_exists(settings.collection):
        return []
    flt = models.Filter(
        must=[
            models.FieldCondition(key="kind", match=models.MatchValue(value="file_card")),
            models.IsEmptyCondition(is_empty=models.PayloadField(key=SOURCE)),
        ]
    )
    return _payloads(flt, ["repo", "path", "sha", "size"])


def count() -> int:
    return get_client().count(settings.collection, exact=True).count


def repo_names() -> list[str]:
    facets = get_client().facet(settings.collection, key="repo", limit=500)
    return sorted(hit.value for hit in facets.hits)


def make_filter(
    repo: str | None = None, also_repos: list[str] | tuple[str, ...] = (), kind: str | None = None
) -> models.Filter:
    """Points that are his own work, or belong to one of the also_repos, optionally inside one repo or of one kind."""
    own = models.FieldCondition(key="origin", match=models.MatchValue(value="own"))
    allowed = [own]
    if also_repos:
        allowed.append(models.FieldCondition(key="repo", match=models.MatchAny(any=list(also_repos))))
    must: list = [models.Filter(should=allowed)]
    if repo:
        must.append(models.FieldCondition(key="repo", match=models.MatchValue(value=repo)))
    if kind:
        must.append(models.FieldCondition(key="kind", match=models.MatchValue(value=kind)))
    return models.Filter(must=must)


def search_dense(vector: list[float], limit: int, flt: models.Filter | None = None) -> list[models.ScoredPoint]:
    return (
        get_client()
        .query_points(
            settings.collection,
            query=vector,
            using="dense",
            query_filter=flt,
            limit=limit,
            with_payload=_WITHOUT_SOURCE,
            search_params=models.SearchParams(exact=True),
        )
        .points
    )


def search_sparse(vector: dict, limit: int, flt: models.Filter | None = None) -> list[models.ScoredPoint]:
    return (
        get_client()
        .query_points(
            settings.collection,
            query=models.SparseVector(**vector),
            using="sparse",
            query_filter=flt,
            limit=limit,
            with_payload=_WITHOUT_SOURCE,
        )
        .points
    )


def search_sparse_file_cards(vector: dict, repo: str, limit: int) -> list[models.ScoredPoint]:
    flt = make_filter(repo)
    flt.must.append(models.FieldCondition(key="kind", match=models.MatchValue(value="file_card")))
    return search_sparse(vector, limit, flt)
