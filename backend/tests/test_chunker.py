import time

from src.config import settings
from src.indexing import chunker
from src.indexing.chunker import chunk_prose

PROSE = " ".join(f"word{i}" for i in range(400)) + "\n\n" + "single line " * 50


def test_small_text_is_one_chunk_with_all_lines():
    text = "line one\nline two\nline three\n"
    [chunk] = chunk_prose(text)
    assert (chunk.index, chunk.start_line, chunk.end_line) == (0, 1, 3)
    assert chunk.text == text.strip()


def test_line_numbers_match_the_source_text(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 60)
    monkeypatch.setattr(settings, "chunk_overlap", 0)
    lines = [f"row {i:02d} " + "x" * 12 for i in range(1, 21)]
    chunks = chunk_prose("\n".join(lines))
    assert len(chunks) > 3
    assert [c.index for c in chunks] == list(range(len(chunks)))
    for c in chunks:
        assert "\n".join(lines[c.start_line - 1 : c.end_line]) == c.text
    assert chunks[0].start_line == 1
    assert chunks[-1].end_line == 20


def test_overlapping_chunks_start_before_the_previous_one_ends(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 80)
    monkeypatch.setattr(settings, "chunk_overlap", 40)
    lines = [f"item {i:02d} " + "y" * 8 for i in range(1, 31)]
    chunks = chunk_prose("\n".join(lines))
    assert any(b.start_line <= a.end_line for a, b in zip(chunks, chunks[1:]))
    for c in chunks:
        assert "\n".join(lines[c.start_line - 1 : c.end_line]) == c.text


def test_empty_and_whitespace_only_text_give_no_chunks():
    assert chunk_prose("") == []
    assert chunk_prose("   \n\n\t \n") == []


def test_chunks_never_exceed_chunk_size(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 120)
    monkeypatch.setattr(settings, "chunk_overlap", 30)
    for text in (PROSE, "x" * 1000):
        chunks = chunk_prose(text)
        assert chunks and all(len(c.text) <= 120 for c in chunks)


def test_spans_cover_the_text_without_gaps_and_overlap_is_bounded(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 120)
    monkeypatch.setattr(settings, "chunk_overlap", 30)
    spans = chunker._spans(PROSE)
    assert spans[0][0] == 0 and spans[-1][1] == len(PROSE)
    rebuilt = PROSE[spans[0][0] : spans[0][1]]
    for (_, prev_end), (start, end) in zip(spans, spans[1:]):
        assert start <= prev_end and prev_end - start <= 30
        rebuilt += PROSE[prev_end:end]
    assert rebuilt == PROSE


def test_start_and_end_lines_match_the_source(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 120)
    monkeypatch.setattr(settings, "chunk_overlap", 30)
    lines = PROSE.splitlines()
    for c in chunk_prose(PROSE):
        first, last = c.text.splitlines()[0], c.text.splitlines()[-1]
        assert first in lines[c.start_line - 1]
        assert last in lines[c.end_line - 1]
        assert c.end_line - c.start_line == len(c.text.splitlines()) - 1


def test_markdown_splits_at_headings(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 40)
    monkeypatch.setattr(settings, "chunk_overlap", 0)
    text = "# One\n" + "a " * 10 + "\n## Two\n" + "b " * 10 + "\n## Three\n" + "c " * 10
    assert [c.text.splitlines()[0] for c in chunk_prose(text)] == ["# One", "## Two", "## Three"]


def test_code_is_cut_like_prose_not_at_definitions(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 40)
    monkeypatch.setattr(settings, "chunk_overlap", 0)
    text = "x = 1\n" * 3 + "def first():\n    return 1\n" + "y = 2\n" * 3
    assert not any(c.text.startswith("def first") for c in chunk_prose(text))


def test_a_long_unbroken_token_is_cut_at_chunk_size(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 50)
    monkeypatch.setattr(settings, "chunk_overlap", 0)
    assert [len(c.text) for c in chunk_prose("z" * 120)] == [50, 50, 20]


def test_a_chunk_cut_from_a_section_keeps_its_headings(monkeypatch):
    monkeypatch.setattr(settings, "chunk_size", 60)
    monkeypatch.setattr(settings, "chunk_overlap", 0)
    text = "# Three projects\n\n## Sasta Ollama\n\n" + "It batches requests. " * 6 + "\n\n```\n# not a heading\n```\n"
    chunks = chunk_prose(text)
    assert chunks[0].heading == "" and chunks[0].text.startswith("# Three projects")
    assert {c.heading for c in chunks[1:]} == {"Three projects > Sasta Ollama"}
    assert chunks[-1].text.startswith("# not a heading")


def test_heading_titles_drop_a_closing_run_of_hashes():
    text = "## Title ##\n# A # B\n### Spaces   \n## C#\n#\n"
    assert [(level, title) for _, level, title in chunker._headings(text)] == [
        (2, "Title"),
        (1, "A # B"),
        (3, "Spaces"),
        (2, "C#"),
    ]


def test_a_long_line_of_hashes_and_spaces_is_read_quickly():
    line = "# " + "# " * 25_000 + " x"
    start = time.perf_counter()
    chunker._headings(line + "\n")
    assert time.perf_counter() - start < 0.5
