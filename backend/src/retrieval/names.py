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


def _spoken_forms(short: str) -> set[str]:
    """Ways an answer says a repo's name: the whole name, "and" for a lone "n", and the last two or more words
    when they are long enough to be a name ("HTTP server" for Multithreaded-Http-Server)."""
    words = [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", short)]
    forms = {"".join(words), "".join("and" if w == "n" else w for w in words)}
    forms |= {"".join(words[i:]) for i in range(1, len(words) - 1)}
    return {f for f in forms if len(f) >= 8} | ({_plain(short)} if len(_plain(short)) >= 4 else set())


def repos_mentioned_in(text: str, repo_names: list[str]) -> list[str]:
    """Like repos_named_in, but also finds the shorter forms an answer uses for a repo. Only for choosing
    which sources to show; search keeps the stricter repos_named_in."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    spans = {
        "".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, min(i + MAX_NAME_WORDS, len(words)) + 1)
    }
    return [full for full in repo_names if _spoken_forms(full.rsplit("/", 1)[-1]) & spans]
