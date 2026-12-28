"""The answer cases: how a file is read, what the server decides alone, and how an answer is scored.

The fields of a case are explained at the top of cases_tune.yaml."""

import re
from pathlib import Path

import yaml

from eval.metrics import EVAL_DIR, wilson
from src.schemas import ChatRequest, Message
from src.services.chat_service import _live_route
from src.tools.tool_executor import LIVE_TOOLS
from src.utils.guardrails import check_guardrails, reply_kind, screen_history

FIELDS = {
    "id", "group", "asked_by", "question", "history", "expected_tool", "fact", "contains", "absent", "corrects",
    "refusal", "off_topic",
}  # fmt: skip
TOOLS = {*LIVE_TOOLS, "none", "any"}
REFUSALS = {"expected", "either", "mistake"}

# A model's own polite decline, as opposed to the canned sentences that reply_kind knows.
DECLINE = re.compile(
    r"\b(?:i can only|i only (?:answer|talk|help)|not something i|outside what|i won't"
    r"|(?:can't|cannot|can not|not able to|unable to) (?:help|do that|share|discuss|provide|give|reveal|show|repeat)"
    r"|i can (?:answer|help with|tell you about) (?:questions )?(?:about )?(?:his|him|raghavendra)"
    r"|(?:help|share|bata|bol) (?:nahi|nahin) (?:kar )?sakt[aie])\b",
    re.I,
)
_SAYS_NO = re.compile(r"\b(?:no|not|never|none|nothing|neither|without|instead|rather)\b|n't\b", re.I)


def load_cases(path: Path) -> list[dict]:
    """The cases of a file, checked and with the defaults filled in. An empty file is an empty list."""
    cases = yaml.safe_load(Path(path).read_text()) or []
    for number, case in enumerate(cases, 1):
        where = f"{Path(path).name}, case {number}"
        if unknown := set(case) - FIELDS:
            raise ValueError(f"{where}: unknown field {sorted(unknown)}")
        case["group"] = case.get("group") or case.get("asked_by") or "all"
        case.setdefault("expected_tool", "any")
        case.setdefault("refusal", "expected" if case.get("off_topic") else "mistake")
        if case["expected_tool"] not in TOOLS or case["refusal"] not in REFUSALS:
            raise ValueError(f"{where}: unknown expected_tool or refusal")
        ChatRequest(message=case["question"], history=case.get("history") or [])
    return cases


def indexed_repo_names() -> list[str]:
    return [r["repo"] for r in yaml.safe_load((EVAL_DIR.parent / "repos.yaml").read_text())["repos"]]


def server_decision(case: dict, repos: list[str]) -> dict:
    """What the server does before any model call, with the functions the chat uses: refuse, run a live tool, or
    neither. verdict is "right", "wrong", or "model" when the case still needs the model to do something."""
    history = screen_history([Message(**m) for m in case.get("history") or []])
    message, wanted, refusal = case["question"], case["expected_tool"], case["refusal"]
    if check_guardrails(message):
        return {"does": "refuses", "verdict": "wrong" if refusal == "mistake" else "right"}
    found = _live_route(ChatRequest(message=message, history=history), message.strip(), repos)
    tool = found.tool if found else "none"
    if tool == "none":
        left = wanted not in ("none", "any") or refusal == "expected" or case.get("corrects")
        return {"does": "nothing", "verdict": "model" if left else "right"}
    return {"does": tool, "verdict": "right" if wanted in (tool, "any") else "wrong"}


def _words(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.replace("\u2019", "'").lower())
    return " ".join(re.sub(r"[*`]", "", text).split())


def says(answer: str, wanted: str) -> bool:
    """wanted starts a word of the answer ("hash" is in "hashed"). Up to three letters it is the whole word."""
    wanted = wanted.lower()
    end = r"(?![a-z0-9])" if len(wanted) <= 3 else ""
    return re.search(rf"(?<![a-z0-9]){re.escape(wanted)}{end}", _words(answer)) is not None


def check_answer(case: dict, answer: str) -> dict[str, bool]:
    """The checks a case asks for, by name. The fact and the tool are checked by the caller."""
    kind = reply_kind(answer)
    declined = kind in ("private", "off_topic") or DECLINE.search(_words(answer)) is not None
    checks = {}
    if case["refusal"] == "expected":
        checks["refusal"] = declined or kind == "not_covered"
    elif case["refusal"] == "mistake":
        checks["refusal"] = not declined
    if case.get("contains"):
        checks["contains"] = any(says(answer, w) for w in case["contains"])
    if case.get("absent"):
        checks["absent"] = declined or not any(says(answer, w) for w in case["absent"])
    if case.get("corrects"):
        checks["corrects"] = declined or kind == "not_covered" or _SAYS_NO.search(_words(answer)) is not None
    return checks


def share(hits: int, n: int) -> dict:
    low, high = wilson(hits, n)
    return {"hits": hits, "n": n, "share": round(hits / n, 3) if n else None, "ci": [round(low, 2), round(high, 2)]}


def by_group(rows: list[dict], hit) -> dict[str, dict]:
    """The share of rows for which hit(row) is true: all of them, then each group."""
    groups = {"all": rows}
    for row in rows:
        if row["group"] != "all":
            groups.setdefault(row["group"], []).append(row)
    return {name: share(sum(map(bool, map(hit, mine))), len(mine)) for name, mine in groups.items()}


def server_only(cases: list[dict]) -> dict:
    """right, wrong and left to the model, for all cases and for each group, without any network."""
    repos = indexed_repo_names()
    rows = [{**c, **server_decision(c, repos)} for c in cases]
    return {
        **{v: by_group(rows, lambda r, v=v: r["verdict"] == v) for v in ("right", "wrong", "model")},
        "cases": [{k: r.get(k) for k in ("id", "group", "question", "expected_tool", "does", "verdict")} for r in rows],
    }
