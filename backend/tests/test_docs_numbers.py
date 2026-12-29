"""The docs repeat the numbers of the three main evals by hand, so they are compared with the result files here."""

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent.parent
RESULTS = REPO / "backend" / "eval" / "results"


@pytest.mark.parametrize("doc", ["README.md", "docs/TESTING.md"])
def test_the_docs_give_the_numbers_of_the_result_files(doc):
    text = (REPO / doc).read_text()
    answers = json.loads((RESULTS / "cases_holdout.json").read_text())["passed"]["all"]
    match = json.loads((RESULTS / "match.json").read_text())["passed"]["all"]
    search = json.loads((RESULTS / "latest.json").read_text())
    n, rate = search["holdout_n"], search["holdout_hit_rate"]
    assert f"{answers['hits']} of {answers['n']}" in text
    assert f"{match['hits']} of {match['n']}" in text
    assert f"{round(rate * n)} of {n}" in text and f"{rate:.2f}" in text and f"{search['holdout_mrr']:.2f}" in text


def test_the_readme_gives_the_same_count_everywhere():
    answers = json.loads((RESULTS / "cases_holdout.json").read_text())["passed"]["all"]
    text = (REPO / "README.md").read_text()
    assert set(re.findall(rf"(\d+) of {answers['n']}\b", text)) == {str(answers["hits"])}
