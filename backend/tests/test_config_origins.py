from src.config import _origins


def test_origins_are_split_on_commas_and_trimmed():
    assert _origins(" https://a.example , https://b.example:8443 ") == ["https://a.example", "https://b.example:8443"]


def test_a_trailing_slash_is_dropped_so_the_origin_still_matches():
    assert _origins("https://a.example/,https://b.example//") == ["https://a.example", "https://b.example"]


def test_empty_entries_allow_nothing():
    assert _origins("") == [] and _origins(" , /,") == []
