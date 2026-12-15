from src.embeddings.embedder import bm25_text, identifier_terms


def test_camel_case_identifiers_are_cut_into_words():
    assert identifier_terms("SlidingWindowAlgorithm") == ["sliding", "window", "algorithm"]
    assert identifier_terms("HTTPServer parseURL") == ["http", "server", "parse", "url"]


def test_snake_case_and_plain_words():
    assert identifier_terms("max_workers is set") == ["max", "workers", "is", "set"]


def test_bm25_text_keeps_the_original_and_adds_split_forms():
    out = bm25_text("uses SlidingWindowAlgorithm and max_workers")
    assert out.startswith("uses SlidingWindowAlgorithm and max_workers")
    assert "sliding window algorithm" in out and "max workers" in out


def test_bm25_text_adds_nothing_for_plain_words():
    assert bm25_text("plain words only") == "plain words only"
