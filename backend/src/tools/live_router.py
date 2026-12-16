"""Decides from the words of a question whether it needs live data, so the server can fetch it before the model
writes a word. A model that is only told to call a tool sometimes answers from old notes instead; this cannot."""

import re
from dataclasses import dataclass

from src.retrieval.names import repos_named_in

SITE_WORDS = {
    "codeforces": r"codeforces|\bcf\b",
    "leetcode": r"leetcode|\blc\b",
    "atcoder": r"atcoder",
    "codechef": r"codechef",
}
_CP = re.compile(
    r"\b(?:rating|ratings|rated|contests?|codeforces|leetcode|atcoder|codechef|submissions?|"
    r"cp\s+(?:profile|rating|stats)|competitive\s+programming|max\s+rating|highest\s+rating)\b"
    r"|\bproblems?\b.*\bsolved\b|\bsolved\b.*\b(?:problems?|questions?)\b|\bhow\s+many\b.*\bsolv(?:e|ed)\b"
    r"|\bcodeforces\b|\bcf\b",
    re.IGNORECASE,
)
# "his profile link", "where can I see his profiles": the links are in the live result. Another site's
# profile (LinkedIn, email, resume) is not a coding profile, so it is left to the notes.
_PROFILE_LINK = re.compile(
    r"\bprofile\s+(?:links?|urls?)\b|\b(?:links?|urls?)\s+(?:to|of|for)\s+(?:his\s+)?(?:\w+\s+)?profiles?\b"
    r"|\bwhere\b.*\b(?:see|find|check|view|look)\b.*\bprofiles?\b"
    r"|\b(?:his|the)\s+(?:coding|cp|competitive(?:\s+programming)?|online\s+judge)\s+(?:profiles?|accounts?|links?)\b"
    r"|\b(?:his|the)\s+profiles\b",
    re.IGNORECASE,
)
_OTHER_PROFILE = re.compile(r"\b(?:linkedin|email|e-mail|resume|cv|portfolio|twitter|instagram|phone)\b", re.IGNORECASE)
_GITHUB_LINK = re.compile(
    r"\bgithub\b.*\b(?:links?|urls?|profile|handle|username|account|id)\b|\b(?:links?|urls?)\b.*\bgithub\b",
    re.IGNORECASE,
)
# "how has he improved on codeforces", "his coding progress over time"
_PROGRESS = re.compile(
    r"\b(?:progress|over\s+time|history|trend|improv\w*|growth|journey)\b"
    r".*\b(?:cp|coding|competitive|dsa|ratings?|contests?)\b"
    r"|\b(?:cp|coding|competitive|dsa|ratings?|contests?)\b.*"
    r"\b(?:progress|over\s+time|history|trend|improv\w*|growth|journey)\b",
    re.IGNORECASE,
)
_NOT_CP_PROGRESS = re.compile(
    r"\b(?:projects?|repos?|repositor(?:y|ies)|commits?|cgpa|grades?|career)\b", re.IGNORECASE
)
_NOW = re.compile(
    r"\b(?:working\s+on|building)\b.*\b(?:now|currently|these\s+days|lately|at\s+the\s+moment)\b"
    r"|\b(?:currently|right\s+now|these\s+days|lately)\b.*\b(?:working\s+on|building)\b"
    r"|\bwhat\s+is\s+he\s+(?:building|working\s+on)\b|\bwhat(?:'s|\s+is)\s+he\s+up\s+to\b"
    r"|\bgithub\s+activity\b|\blatest\s+work\b",
    re.IGNORECASE,
)
_RECENT = r"(?:latest|recent|recently|newest|new|last|lately)"
_REPO_WORDS = r"(?:repos?|repositor(?:y|ies)|projects?|commits?|pushes|pushed|github)"
_LATEST_REPOS = re.compile(rf"\b{_RECENT}\b.*\b{_REPO_WORDS}\b|\b{_REPO_WORDS}\b.*\b{_RECENT}\b", re.IGNORECASE)
_ACTIVITY = re.compile(
    r"\b(?:latest|recent|recently|newest|last|lately|commits?|activity|updated|updates?|changed|changes|"
    r"pushed|working\s+on)\b",
    re.IGNORECASE,
)
_FOLLOW_UP = re.compile(
    r"\b(?:and|what\s+about|how\s+about|recent|latest|last|max|highest|those|that|it|them|there|also)\b", re.IGNORECASE
)
FOLLOW_UP_MAX_WORDS = 10


@dataclass(frozen=True)
class Route:
    tool: str
    arguments: dict


def _site(question: str) -> str:
    named = [site for site, words in SITE_WORDS.items() if re.search(words, question, re.IGNORECASE)]
    return named[0] if len(named) == 1 else "all"


def _direct(question: str, repo_names: list[str]) -> Route | None:
    if _CP.search(question):
        site = _site(question)
        # "his github and leetcode links": the all-sites result also carries the GitHub link
        return Route("get_cp_profiles", {"site": "all" if _GITHUB_LINK.search(question) else site})
    if _PROGRESS.search(question) and not _NOT_CP_PROGRESS.search(question):
        return Route("get_cp_profiles", {"site": _site(question)})
    named = repos_named_in(question, repo_names)
    if not named and _GITHUB_LINK.search(question) and not _OTHER_PROFILE.search(question):
        return Route("list_my_repos", {})
    if _PROFILE_LINK.search(question) and not _OTHER_PROFILE.search(question):
        return Route("get_cp_profiles", {"site": "all"})
    if len(named) == 1 and _ACTIVITY.search(question):
        return Route("get_repo_activity", {"repo": named[0].rsplit("/", 1)[-1]})
    if _NOW.search(question) or _LATEST_REPOS.search(question):
        return Route("list_my_repos", {})
    return None


def route(question: str, previous_user_question: str | None, repo_names: list[str]) -> Route | None:
    """The live tool this question needs, or None. A short follow-up ("and on that site?", "what about his
    max?") takes the route of the question before it, with the site it names if it names one."""
    found = _direct(question, repo_names)
    if found or not previous_user_question:
        return found
    if len(question.split()) <= FOLLOW_UP_MAX_WORDS and _FOLLOW_UP.search(question):
        earlier = _direct(previous_user_question, repo_names)
        if earlier and earlier.tool == "get_cp_profiles":
            site = _site(question)
            site = earlier.arguments["site"] if site == "all" else site
            return Route("get_cp_profiles", {"site": site})
        return earlier
    return None
