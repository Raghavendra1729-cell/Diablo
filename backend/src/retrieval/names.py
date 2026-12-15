import re

MAX_NAME_WORDS = 6


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def repos_named_in(text: str, repo_names: list[str]) -> list[str]:
    """Full names of the repos a message mentions. "persona ai", "Persona-AI" and
    "personaai" all name Persona-Ai. Names shorter than four letters are skipped."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    spans = {
        "".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, min(i + MAX_NAME_WORDS, len(words)) + 1)
    }
    found = []
    for full in repo_names:
        short = _plain(full.rsplit("/", 1)[-1])
        if len(short) >= 4 and short in spans:
            found.append(full)
    return found
