"""Prompts hold behaviour only; the student's name is the one allowed fact."""

import re
from datetime import date
from pathlib import Path

import pytest
import yaml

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
projects = RESUME.split("## Projects", 1)[1]
TITLES = [m.split(" - ")[0].strip() for m in re.findall(r"^### (.+)$", projects, re.M)]
NUMBERS = {n for n in re.findall(r"\d{3,}", RESUME) if not (len(n) == 4 and 2000 <= int(n) <= 2099)}


def _texts():
    out = []
    for channel in ("web", "voice"):
        out.append(build_system_prompt(channel))
        out.append("\n".join(m["content"] for m in build_messages(channel, [], "Hello", [], date(2026, 1, 2))))
    return out


def _has_word(word, text):
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I) is not None


@pytest.mark.parametrize("text", _texts(), ids=["web", "web-messages", "voice", "voice-messages"])
def test_no_personal_facts(text):
    found = [w for w in BANNED + REPOS + TITLES if _has_word(w, text)]
    found += [n for n in NUMBERS if re.search(rf"(?<!\d){n}(?!\d)", text)]
    assert not found
