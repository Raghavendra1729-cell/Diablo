import pytest

from src.retrieval.names import repos_mentioned_in, repos_named_in

NAMES = ["me/Persona-Ai", "me/WebCloner", "me/Lost-n-Found", "me/CN", "me/Multithreaded-Http-Server"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("what personas does Persona AI have?", ["me/Persona-Ai"]),
        ("tell me about persona-ai and webcloner", ["me/Persona-Ai", "me/WebCloner"]),
        ("How does Lost n Found do chat?", ["me/Lost-n-Found"]),
        ("the multithreaded http server", ["me/Multithreaded-Http-Server"]),
        ("is he a good person?", []),
        ("what did he learn in cn class", []),
        ("personal projects", []),
    ],
)
def test_repos_named_in(text, expected):
    assert repos_named_in(text, NAMES) == expected


def test_a_name_of_up_to_six_words_is_found():
    assert repos_named_in("tell me about the really long name", ["me/Really-Long-Name-For-A-Repo"]) == []
    assert repos_named_in("the really long name for a repo", ["me/Really-Long-Name-For-A-Repo"]) == [
        "me/Really-Long-Name-For-A-Repo"
    ]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("the HTTP server uses a pool", ["me/Multithreaded-Http-Server"]),
        ("Lost and Found has chat", ["me/Lost-n-Found"]),
        ("PERSONA-AI has personas", ["me/Persona-Ai"]),
        ("a server", []),
        ("he likes webs", []),
    ],
)
def test_repos_mentioned_in_finds_shorter_spoken_forms(text, expected):
    assert repos_mentioned_in(text, NAMES) == expected


def test_search_does_not_use_the_spoken_forms():
    assert repos_named_in("the HTTP server", NAMES) == []
