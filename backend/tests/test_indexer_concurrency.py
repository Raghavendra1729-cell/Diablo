import asyncio

from src.indexing import indexer
from src.indexing.github import FileChange


def test_files_are_indexed_a_few_at_a_time(monkeypatch):
    running, peak = 0, 0

    async def slow_index(run, change):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return True

    async def no_facts(repo, sha, include_paths, third_party_paths, own_work):
        return indexer._Run(
            repo, sha, include_paths, third_party_paths, own_work, False, None, False, indexer.IndexResult()
        )

    async def no_card(run):
        pass

    monkeypatch.setattr(indexer, "_index_changed", slow_index)
    monkeypatch.setattr(indexer, "_start", no_facts)
    monkeypatch.setattr(indexer, "_refresh_repo_card", no_card)
    changes = [FileChange("added", f"f{i}.py", None, "s") for i in range(40)]
    result = asyncio.run(indexer.apply_changes("me/demo", "sha", changes, None))
    assert result.files_changed == 40
    assert peak == indexer.FILE_CONCURRENCY
