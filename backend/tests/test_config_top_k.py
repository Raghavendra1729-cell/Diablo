import pytest

from src.config import _load_yaml, load_settings

YAML_TOP_K = _load_yaml()["retrieval"]["top_k"]


def test_top_k_defaults_to_yaml(monkeypatch):
    monkeypatch.delenv("RETRIEVAL_TOP_K", raising=False)
    assert load_settings().top_k == YAML_TOP_K


def test_top_k_empty_uses_yaml(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_TOP_K", "")
    assert load_settings().top_k == YAML_TOP_K


@pytest.mark.parametrize("raw", ["1", "12", "20"])
def test_top_k_override(monkeypatch, raw):
    monkeypatch.setenv("RETRIEVAL_TOP_K", raw)
    assert load_settings().top_k == int(raw)


@pytest.mark.parametrize("raw", ["0", "21", "-3", "six", "2.5"])
def test_top_k_rejects_bad_values(monkeypatch, raw):
    monkeypatch.setenv("RETRIEVAL_TOP_K", raw)
    with pytest.raises(ValueError, match="RETRIEVAL_TOP_K must be an integer from 1 to 20"):
        load_settings()
