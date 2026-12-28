import pytest

from eval.metrics import (
    check_gate,
    fact_recall,
    first_hit_rank,
    groundedness,
    group_stats,
    hit_rate_and_mrr,
    refusal_table,
    wilson,
)
from src.utils.guardrails import is_refusal

A, B, C = ("r", "a.py"), ("r", "b.py"), ("r", "c.py")


def test_hit_rate_and_mrr_hand_worked():
    cases = [
        ([A, B], [A]),  # rank 1
        ([B, C, A], [A]),  # rank 3
        ([B, C], [A]),  # miss
        ([C, B, A], [B, A]),  # rank 2, first of two expected
        ([A], [A, B]),  # rank 1
    ]
    ranks = [first_hit_rank(got, exp) for got, exp in cases]
    assert ranks == [1, 3, None, 2, 1]
    hit_rate, mrr = hit_rate_and_mrr(ranks)
    assert hit_rate == pytest.approx(4 / 5)
    assert mrr == pytest.approx((1 + 1 / 3 + 0 + 1 / 2 + 1) / 5)


def test_same_path_in_other_repo_is_not_a_hit():
    assert first_hit_rank([("other", "a.py")], [A]) is None


def test_groundedness_crafted_sentences():
    chunk = ["The server uses a ThreadPoolExecutor with max_workers set to ten for requests."]
    supported = "The server uses a ThreadPoolExecutor with max_workers for requests."
    invented = "Kubernetes autoscaling handles millions of concurrent websocket sessions."
    assert groundedness(supported, chunk) == 1.0
    assert groundedness(f"{supported} {invented}", chunk) == 0.5
    assert groundedness(invented, chunk) == 0.0


def test_groundedness_skips_short_sentences():
    chunk = ["alpha beta gamma delta epsilon"]
    assert groundedness("Yes. Done here.", chunk) is None
    assert groundedness("Yes. alpha beta gamma delta.", chunk) == 1.0


def test_groundedness_sixty_percent_boundary():
    chunk = ["alpha beta gamma"]
    assert groundedness("alpha beta gamma delta epsilon", chunk) == 1.0
    assert groundedness("alpha beta delta epsilon zeta", chunk) == 0.0


def test_fact_recall_is_case_insensitive():
    assert fact_recall(
        "It uses threadpoolexecutor and returns 201 Created", ["ThreadPoolExecutor", "201 created", "405"]
    ) == pytest.approx(2 / 3)
    assert fact_recall("anything", []) is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I do not have that information in my data.", True),
        ("Sorry, I don't know.", True),
        ("There is no information about that.", True),
        ("He built a chat agent in Python.", False),
    ],
)
def test_refusal_phrases(text, expected):
    assert is_refusal(text) is expected


def test_refusal_table_counts():
    table = refusal_table(answerable_scores=[0.55, 0.72, 0.9], unanswerable_scores=[0.4, 0.62, 0.66])
    assert [t["threshold"] for t in table] == [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8]
    by_t = {t["threshold"]: t for t in table}
    assert (by_t[0.5]["refused_unanswerable"], by_t[0.5]["false_refusals"]) == (1, 0)
    assert (by_t[0.65]["refused_unanswerable"], by_t[0.65]["false_refusals"]) == (2, 1)
    assert (by_t[0.8]["refused_unanswerable"], by_t[0.8]["false_refusals"]) == (3, 2)


def test_gate_flags_each_failing_metric():
    values = {"hit_rate": 0.8, "mrr": 0.5}
    assert check_gate(values, {"min_hit_rate": 0.7, "min_mrr": 0.5}) == []
    failed = check_gate(values, {"min_hit_rate": 0.9, "min_mrr": 0.6})
    assert len(failed) == 2 and "hit_rate" in failed[0] and "mrr" in failed[1]


def test_retrieval_main_exit_code(monkeypatch, tmp_path):
    from eval import retrieval

    result = fake_result()
    monkeypatch.setattr(retrieval, "run", lambda date=None: result)
    monkeypatch.setattr(retrieval, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(retrieval, "load_thresholds", lambda: {"retrieval": {"min_hit_rate": 0.6, "min_mrr": 0.0}})
    monkeypatch.setattr(retrieval, "git_sha", lambda: "abc1234")
    monkeypatch.setattr("sys.argv", ["retrieval"])
    assert retrieval.main() == 1
    monkeypatch.setattr("sys.argv", ["retrieval", "--no-gate"])
    assert retrieval.main() == 0
    monkeypatch.setattr(retrieval, "load_thresholds", lambda: {"retrieval": {"min_hit_rate": 0.5, "min_mrr": 0.4}})
    monkeypatch.setattr("sys.argv", ["retrieval"])
    assert retrieval.main() == 0
    assert (tmp_path / "latest.json").exists() and (tmp_path / "latest.md").exists()


def test_git_sha_uses_describe_with_dirty(monkeypatch):
    from types import SimpleNamespace

    from eval import retrieval

    calls = []
    monkeypatch.setattr(retrieval.settings, "git_sha", "dev")
    monkeypatch.setattr(
        retrieval.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(stdout="abc1234-dirty\n")
    )
    assert retrieval.git_sha() == "abc1234-dirty"
    assert calls == [["git", "describe", "--always", "--dirty"]]


def test_dirty_tree_refuses_to_write_retrieval_results(monkeypatch, tmp_path, capsys):
    from eval import retrieval

    monkeypatch.setattr(retrieval, "git_sha", lambda: "abc1234-dirty")
    monkeypatch.setattr(retrieval, "run", lambda: pytest.fail("must not run"))
    monkeypatch.setattr(retrieval, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["retrieval"])
    assert retrieval.main() == 2
    assert "dirty" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_allow_dirty_writes_results(monkeypatch, tmp_path):
    from eval import retrieval

    result = fake_result()
    monkeypatch.setattr(retrieval, "git_sha", lambda: "abc1234-dirty")
    monkeypatch.setattr(retrieval, "run", lambda date=None: result)
    monkeypatch.setattr(retrieval, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["retrieval", "--allow-dirty", "--no-gate"])
    assert retrieval.main() == 0
    assert (tmp_path / "latest.json").exists()


def test_dirty_tree_refuses_to_write_answer_results(monkeypatch, tmp_path):
    from eval import answers, retrieval

    monkeypatch.setattr(retrieval, "git_sha", lambda: "abc1234-dirty")
    monkeypatch.setattr(answers, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["answers", "--mock"])
    assert answers.main() == 2
    assert list(tmp_path.iterdir()) == []


def fake_result():
    stats = {"n": 4, "hits": 2, "hit_rate": 0.5, "ci": [0.15, 0.85], "mrr": 0.4}
    return {
        "date": "2026-12-14",
        "collection": "c",
        "points": 10,
        "k": 4,
        "git_sha": "abc",
        "git_dirty": False,
        "holdout_hit_rate": 0.5,
        "holdout_mrr": 0.4,
        "repeat_identical": True,
        "split": {"tune": {"overall": stats, "docs": stats}, "holdout": {"overall": stats}},
        "provenance": {"questions": 5, "violations": 0},
        "refusal_table": [],
        "code_read": {"direct": stats, "end_to_end": stats},
    }


def test_retrieval_markdown_shows_n_and_the_interval():
    from eval import retrieval

    md = retrieval.to_markdown(fake_result())
    assert "0.50 (0.15 to 0.85), MRR 0.40, n=4" in md
    assert md.endswith("What I tried is in [experiments.md](../experiments.md).\n")


def test_wilson_interval_for_8_of_10():
    low, high = wilson(8, 10)
    assert low == pytest.approx(0.4902, abs=1e-3)
    assert high == pytest.approx(0.9433, abs=1e-3)


def test_wilson_interval_edges():
    assert wilson(0, 0) == (0.0, 0.0)
    assert wilson(0, 10)[0] == 0.0
    assert wilson(10, 10)[1] == pytest.approx(1.0)


def test_group_stats_counts_hits_and_mrr():
    stats = group_stats([1, None, 2, 4])
    assert (stats["n"], stats["hits"], stats["hit_rate"]) == (4, 3, 0.75)
    assert stats["mrr"] == pytest.approx((1 + 1 / 2 + 1 / 4) / 4)
    assert stats["ci"] == list(wilson(3, 4))


def test_every_golden_question_has_needs_and_split():
    from eval.metrics import load_golden

    golden = load_golden()
    assert all(q["split"] in ("tune", "holdout") for q in golden)
    assert all((q["needs"] == "refuse") == (not q["answerable"]) for q in golden)
    assert {q["needs"] for q in golden} == {"profile", "docs", "code", "refuse"}


def test_golden_labels_for_his_own_notes_still_hold():
    """The notes change. Three labels once expected ratings that had been taken out of the resume file."""
    from eval.metrics import EVAL_DIR, load_golden

    root = EVAL_DIR.parents[1]
    for q in load_golden():
        own = [e["path"] for e in q.get("expected") or [] if e["repo"].endswith("/Diablo") and e["path"]]
        assert all((root / path).is_file() for path in own), q["id"]
        if own and len(own) == len(q["expected"]):
            text = " ".join(" ".join((root / path).read_text().split()) for path in own).lower()
            assert all(fact.lower() in text for fact in q.get("facts") or []), q["id"]
