"""Decides from the words of a question whether it needs live data, so the server can fetch it before the model
writes a word. A model that is only told to call a tool sometimes answers from old notes instead; this cannot."""

import re
from dataclasses import dataclass

from src.retrieval.names import repos_mentioned_in, repos_named_in

SITE_WORDS = {
    "codeforces": r"codeforces|\bcf\b",
    "leetcode": r"leetcode|\blc\b",
    "atcoder": r"atcoder",
    "codechef": r"codechef",
}
# The words a live question turns on. A missing letter, two swapped letters or a wrong double letter is repaired.
_SPELLED = (
    "codeforces leetcode atcoder codechef rating ratings contest contests commit commits committed latest lately "
    "recent recently building currently repository repositories submissions"
).split()
_SPLIT_SITE = re.compile(r"\b(code)\s+(forces|chef)\b|\b(leet)\s+(code)\b|\b(at)\s+(coder)\b", re.IGNORECASE)
_CP = re.compile(
    r"\b(?:codeforces|leetcode|atcoder|codechef|cf|lc|cp\s+(?:profile|rating|stats)|competitive\s+programming)\b",
    re.IGNORECASE,
)
# These also fit an app of his ("how are results rated in ..."), so they do not count next to a project.
_CP_MAYBE = re.compile(
    r"\b(?:ratings?|rated|contests?|submissions?)\b"
    r"|\bproblems?\b.*\bsolved\b|\bsolved\b.*\b(?:problems?|questions?)\b|\bhow\s+many\b.*\bsolv(?:e|ed)\b"
    r"|\bproblems?\b.*\bsolving\b.*\b(?:now|today|lately|recently|this\s+(?:week|month))\b",
    re.IGNORECASE,
)
_ABOUT_A_PROJECT = re.compile(r"\b(?:which|what)\s+(?:of\s+his\s+)?(?:projects?|repos?|apps?|tools?)\b", re.IGNORECASE)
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
    r"|\bgithub\s+activity\b|\blatest\s+work\b"
    r"|\bhe\b.*\b(?:built|shipped|released|started|made)\b.*\b(?:new|recently|lately|this\s+(?:week|month))\b"
    r"|\bdid\s+he\s+(?:build|make|ship|push|start|release)\b.*\b(?:last|recently|lately|this\s+(?:week|month))\b"
    r"|\bprojects?\s+is\s+he\s+on\b"
    # Hindi and Telugu in Latin letters: "kya bana raha hai", "em chestunnadu".
    r"|\bkya\b.*\b(?:bana|kar)\s+rah[aei]\b|\be(?:m|mi|nti)\b.*\bchest?h?unna\w*",
    re.IGNORECASE,
)
_RECENT = r"(?:latest|recent|recently|newest|new|last|lately)"
_REPO_WORDS = r"(?:repos?|repositor(?:y|ies)|projects?|commit(?:s|ted)?|pushes|pushed|github)"
_LATEST_REPOS = re.compile(rf"\b{_RECENT}\b.*\b{_REPO_WORDS}\b|\b{_REPO_WORDS}\b.*\b{_RECENT}\b", re.IGNORECASE)
_ACTIVITY = re.compile(
    r"\b(?:latest|recent|recently|newest|lately|commit(?:s|ted)?|activity|updated|updates?|changed|changes|pushed|"
    r"work(?:ing|ed)\s+on|maintained|abandoned|last\b.*\b(?:push|update|change|touch|work|edit)(?:e?d)?|"
    r"(?:push|update|change|touch|work|edit)\s+last)\b",
    re.IGNORECASE,
)
# "How does it push updates?" asks about the code, not about what happened lately.
_HOW_IT_WORKS = re.compile(
    r"\W*(?:and\s+)?(?:(?:how|why)\s+(?:does|do|did|is|are|can)|does\s+(?!he\b|his\b|it\b|this\b)\w+)\b", re.IGNORECASE
)
_AND_THEN = re.compile(r"\?\s+(?:and\s+)?|,?\s+and\s+(?=(?:what|when|which|is|has|did)\b)", re.IGNORECASE)
_ABOUT_THAT_REPO = re.compile(r"\b(?:it|its|this|that|the\s+(?:repo|project)|commits?)\b", re.IGNORECASE)
_ALL_REPOS = re.compile(r"\b(?:his|repos|repositories|projects|github)\b", re.IGNORECASE)
_FOLLOW_UP = re.compile(
    r"\b(?:and|what\s+about|how\s+about|recent|latest|last|max|highest|those|that|it|them|there|also)\b", re.IGNORECASE
)
# A follow-up has no words of its own. One other word ("and what did he study there?") is a new subject.
_FOLLOW_UP_WORDS = set(
    "a all also and any are at before best better compare contest contests count current did do does for good "
    "has have he highest him his how in is it last latest lowest many max more most much now of ok on one ones or "
    "other others overall peak please problem problems rank ranked rating ratings recent same site sites so solve "
    "solved than that the their them then there these this those to too was were what when which who with".split()
)

FOLLOW_UP_MAX_WORDS = 10


def _typos() -> dict[str, str]:
    table = {}
    for word in _SPELLED:
        for base in {word, re.sub(r"(.)\1", r"\1", word)}:
            table[base] = word
            for i in range(1, len(base)):
                table.setdefault(base[:i] + base[i + 1 :], word)
                table.setdefault(base[:i] + base[i : i + 2][::-1] + base[i + 2 :], word)
    return {typo: word for typo, word in table.items() if typo not in _SPELLED}


_TYPOS = _typos()


def _tidy(question: str) -> str:
    joined = _SPLIT_SITE.sub(lambda m: "".join(g for g in m.groups() if g), question)
    return re.sub(r"[A-Za-z]{4,}", lambda m: _TYPOS.get(m[0].lower(), m[0]), joined)


@dataclass(frozen=True)
class Route:
    tool: str
    arguments: dict


def _site(question: str) -> str:
    named = [site for site, words in SITE_WORDS.items() if re.search(words, question, re.IGNORECASE)]
    return named[0] if len(named) == 1 else "all"


def _repos_in(question: str, repo_names: list[str]) -> list[str]:
    """The repos a question names, also as "the gateway" when only one repo's name ends in that word."""
    if found := repos_named_in(question, repo_names) or repos_mentioned_in(question, repo_names):
        return found
    said = {w.lower() for w in re.findall(r"\b(?:the|his)\s+([a-z]{6,})\b", question, re.IGNORECASE)}
    found = [name for name in repo_names if re.split(r"[^a-z0-9]+", name.lower())[-1] in said]
    return found if len(found) == 1 else []


def _direct(question: str, repo_names: list[str]) -> Route | None:
    named = _repos_in(question, repo_names)
    about_an_app = named or _ABOUT_A_PROJECT.search(question)
    if _CP.search(question) or (_CP_MAYBE.search(question) and not about_an_app):
        site = _site(question)
        # "his github and leetcode links": the all-sites result also carries the GitHub link
        return Route("get_cp_profiles", {"site": "all" if _GITHUB_LINK.search(question) else site})
    if _PROGRESS.search(question) and not _NOT_CP_PROGRESS.search(question):
        return Route("get_cp_profiles", {"site": _site(question)})
    if not named and _GITHUB_LINK.search(question) and not _OTHER_PROFILE.search(question):
        return Route("list_my_repos", {})
    if _PROFILE_LINK.search(question) and not _OTHER_PROFILE.search(question):
        return Route("get_cp_profiles", {"site": "all"})
    if _HOW_IT_WORKS.match(question):
        return None
    if len(named) == 1 and _ACTIVITY.search(question):
        return _activity_of(named[0])
    if _NOW.search(question) or _LATEST_REPOS.search(question):
        return Route("list_my_repos", {})
    return None


def _activity_of(repo: str) -> Route:
    return Route("get_repo_activity", {"repo": repo.rsplit("/", 1)[-1]})


def _is_follow_up(question: str) -> bool:
    words = re.findall(r"[a-z]+", question.lower())
    own = [w for w in words if w not in _FOLLOW_UP_WORDS and w not in SITE_WORDS]
    return len(words) <= FOLLOW_UP_MAX_WORDS and not own and _FOLLOW_UP.search(question) is not None


def _repo_asked_about(question: str, previous: list[str], repo_names: list[str]) -> str | None:
    """The repo of an earlier question, for "when did he last update it?"."""
    if not _ACTIVITY.search(question) or not _ABOUT_THAT_REPO.search(question) or _HOW_IT_WORKS.match(question):
        return None
    if _ALL_REPOS.search(question) or _repos_in(question, repo_names):
        return None
    named = next((found for q in reversed(previous) if (found := _repos_in(q, repo_names))), [])
    return named[0] if len(named) == 1 else None


def _second_question(question: str, repo_names: list[str]) -> Route | None:
    """The route of a later part, as in "How does it work, and what did he push last?"."""
    first, *others = _AND_THEN.split(question)
    about = [first] if _repos_in(first, repo_names) else []
    for other in others:
        if repo := _repo_asked_about(other, about, repo_names):
            return _activity_of(repo)
        if found := _direct(other, repo_names):
            return found
    return None


def route(question: str, previous: list[str], repo_names: list[str]) -> Route | None:
    """The live tool this question needs, or None. previous holds the visitor's earlier questions, oldest first.
    A short follow-up ("and on that site?", "what about his max?") takes the route of the question before it, with
    the site it names if it names one."""
    question = _tidy(question)
    if repo := _repo_asked_about(question, previous, repo_names):
        return _activity_of(repo)
    found = _direct(question, repo_names) or _second_question(question, repo_names)
    if found or not previous or not _is_follow_up(question):
        return found
    earlier = route(previous[-1], previous[:-1], repo_names)
    if earlier and earlier.tool == "get_cp_profiles":
        site = _site(question)
        return Route("get_cp_profiles", {"site": earlier.arguments["site"] if site == "all" else site})
    return earlier
