"""Prompts hold behaviour only; the student's name is the one allowed fact."""

import re
from datetime import date
from pathlib import Path

import pytest
import yaml

from src.prompts.match_prompts import check_messages, read_messages
from src.prompts.prompt_templates import build_messages, build_system_prompt

ROOT = Path(__file__).resolve().parents[1]
RESUME = (ROOT / "data" / "resume.md").read_text()

BANNED = [
    "LeetCode",
    "Codeforces",
    "CodeChef",
    "AtCoder",
    "CGPA",
    "Dean's List",
    "BITS",
    "Scaler",
    "Bengaluru",
    "internship",
]
REPOS = [r["repo"].split("/")[-1] for r in yaml.safe_load((ROOT / "repos.yaml").read_text())["repos"]]
REPOS = [r for r in REPOS if r.lower() != "diablo"]
PROJECTS = re.findall(r"^- ([^:(]+?)(?: \(.*?\))?:", RESUME.split("## Projects", 1)[1], re.M)
TITLES = [title for title in PROJECTS if title != "Diablo"]
NUMBERS = {n for n in re.findall(r"\d{3,}", RESUME) if not (len(n) == 4 and 2000 <= int(n) <= 2099)}
# The one line that may name his main projects, so that a vague question starts with them.
LEAD_WITH = 'For "who is he",'


def _joined(messages):
    return "\n".join(m["content"] for m in messages)


def _texts():
    out = {
        "match-read": _joined(read_messages("Hello")),
        "match-check": _joined(check_messages([("Hello", {1: "Hi"})])),
    }
    for channel in ("web", "voice"):
        out[channel] = build_system_prompt(channel)
        out[f"{channel}-messages"] = _joined(build_messages(channel, [], "Hello", [], date(2026, 1, 2)))
    return out


def _has_word(word, text):
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I) is not None


def _facts_in(text):
    found = [w for w in BANNED + REPOS + TITLES if _has_word(w, text)]
    return found + [n for n in NUMBERS if re.search(rf"(?<!\d){n}(?!\d)", text)]


@pytest.mark.parametrize("text", _texts().values(), ids=_texts())
def test_no_personal_facts(text):
    assert not _facts_in("\n".join(line for line in text.splitlines() if not line.startswith(LEAD_WITH)))


@pytest.mark.parametrize("channel", ["web", "voice"])
def test_only_one_line_of_the_chat_prompt_names_his_main_projects(channel):
    assert TITLES == ["LLM gateway", "Sasta Ollama"]
    [line] = [line for line in build_system_prompt(channel).splitlines() if _facts_in(line)]
    assert line.startswith(LEAD_WITH) and _facts_in(line) == TITLES
