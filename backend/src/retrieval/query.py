import re

from src.retrieval.names import repos_named_in
from src.schemas import Message

_PRONOUN = re.compile(r"\b(?:it|its|that|this|they|them|their|those|these)\b", re.IGNORECASE)
_OPENER = re.compile(r"\s*(?:and|what\s+about|how\s+about)\b", re.IGNORECASE)
_SWITCH = re.compile(r"\b(?:other|another|different)\b", re.IGNORECASE)
SHORT_WORDS = 3
USER_TURNS = 2


def _is_follow_up(message: str) -> bool:
    refers_back = bool(_PRONOUN.search(message))
    if _SWITCH.search(message) and not refers_back:
        return False
    return len(message.split()) <= SHORT_WORDS or refers_back or bool(_OPENER.match(message))


def _last_repo_named(history: list[Message], repo_names: list[str]) -> str | None:
    own = [n for n in repo_names if n.split("/")[0].lower() != n.rsplit("/", 1)[-1].lower()]
    for turn in reversed(history):
        if found := repos_named_in(turn.content, own):
            return found[0]
    return None


def rewrite(message: str, history: list[Message], repo_names: list[str]) -> str:
    """The search query for a message. A follow-up that names no repo gets the repo the conversation was
    about and the last questions in front of it."""
    if repos_named_in(message, repo_names) or not _is_follow_up(message):
        return message
    asked = [m.content for m in history if m.role == "user"][-USER_TURNS:]
    repo = _last_repo_named(history, repo_names)
    lead = [repo.rsplit("/", 1)[-1]] if repo else []
    return " ".join([*lead, *asked, message]).strip()
