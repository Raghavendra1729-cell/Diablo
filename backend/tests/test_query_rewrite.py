"""Follow-ups, using the 10-turn conversation from the live test (tags LC1 to LC10)."""

import pytest

from src.retrieval.query import rewrite
from src.schemas import Message

REPOS = ["me/Multithreaded-Http-Server", "me/Portfolio", "me/Lost-n-Found", "me/Persona-Ai"]

LC = [
    ("user", "tell me about his multithreaded http server project"),
    ("assistant", "It is a C++ HTTP server with a thread pool."),
    ("user", "how does it handle many requests at once?"),
    ("assistant", "A fixed pool of worker threads takes connections from a queue."),
    ("user", "how many threads in the pool?"),
    ("assistant", "Eight."),
    ("user", "what would you improve in it?"),
    ("assistant", "He wrote that he would add epoll."),
]
HISTORY = [Message(role=r, content=c) for r, c in LC]


def test_a_pronoun_follow_up_gets_the_repo_and_the_last_two_questions():
    query = rewrite("ok and going back to the first thing you said - what language is it written in?", HISTORY, REPOS)
    assert query.startswith("Multithreaded-Http-Server how many threads in the pool? what would you improve in it?")
    assert query.endswith("what language is it written in?")


def test_the_last_repo_named_wins():
    history = [
        *HISTORY,
        Message(role="user", content="and what is in Portfolio?"),
        Message(role="assistant", content="A site."),
    ]
    assert rewrite("what stack does it use?", history, REPOS).startswith("Portfolio ")


def test_the_repo_can_be_named_by_the_assistant():
    history = [
        Message(role="user", content="what is his best project?"),
        Message(role="assistant", content="Lost-n-Found."),
    ]
    assert rewrite("what is it built with?", history, REPOS).startswith("Lost-n-Found what is his best project?")


@pytest.mark.parametrize("message", ["and the stack?", "what about gzip", "How about testing", "why?"])
def test_short_and_opener_follow_ups_are_rewritten(message):
    assert rewrite(message, HISTORY, REPOS).startswith("Multithreaded-Http-Server")


def test_a_new_self_contained_question_is_left_alone():
    assert rewrite("What did he study at university and where?", HISTORY, REPOS) == (
        "What did he study at university and where?"
    )


def test_a_message_that_names_a_repo_is_left_alone():
    assert rewrite("what language is it written in for Portfolio?", HISTORY, REPOS) == (
        "what language is it written in for Portfolio?"
    )


def test_no_history_means_no_change():
    assert rewrite("what language is it written in?", [], REPOS) == "what language is it written in?"


def test_without_a_repo_in_the_conversation_only_the_previous_question_is_added():
    history = [Message(role="user", content="what is his degree?"), Message(role="assistant", content="BTech.")]
    assert rewrite("and the cgpa for it?", history, REPOS) == "what is his degree? and the cgpa for it?"


def test_the_profile_repo_named_in_a_link_is_not_the_topic():
    repos = ["me/me", "me/sasta-ollama", "me/Portfolio"]
    history = [
        Message(role="user", content="tell me about Portfolio"),
        Message(role="assistant", content="See github.com/me/sasta-ollama for the server."),
    ]
    assert rewrite("how does it work?", history, repos).startswith("sasta-ollama ")
    history = [Message(role="user", content="who is he?"), Message(role="assistant", content="See github.com/me/me")]
    assert rewrite("how does it work?", history, repos) == "who is he? how does it work?"


def test_asking_for_another_project_searches_the_message_alone():
    message = "what about his other AI project, the browser one?"
    assert rewrite(message, HISTORY, REPOS) == message


def test_what_else_keeps_the_context():
    query = rewrite("what else is in it?", HISTORY, REPOS)
    assert query.startswith("Multithreaded-Http-Server ")
    assert query.endswith("what else is in it?")


def test_another_without_a_pronoun_is_a_switch():
    assert rewrite("show me another project", HISTORY, REPOS) == "show me another project"


def test_another_with_a_pronoun_keeps_the_context():
    assert rewrite("is there another way it handles that?", HISTORY, REPOS).startswith("Multithreaded-Http-Server ")


def test_a_bare_what_else_did_he_build_is_searched_on_its_own():
    assert rewrite("what else did he build?", HISTORY, REPOS) == "what else did he build?"
