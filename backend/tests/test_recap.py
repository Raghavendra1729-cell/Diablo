import pytest

from src.services.chat_service import _RECAP


@pytest.mark.parametrize(
    "message",
    [
        "summarise our conversation",
        "recap this chat so far",
        "summarise what you told me",
        "what have we covered?",
        "summarise everything above",
        "summarise everything we discussed",
        "Summarize the conversation.",
        "what did we discuss",
        "summarise the conversation we had",
        "please summarize the conversation in two lines",
    ],
)
def test_a_recap_of_the_conversation_skips_search(message):
    assert _RECAP.search(message)


@pytest.mark.parametrize(
    "message",
    [
        "summarise the chat app he built",
        "recap of the Persona chat project",
        "summarise his resume",
        "summarise his work so far",
        "summarise his experience so far in one line",
        "recap the project so far",
        "sum up his projects so far",
        "what did he build with a chat interface?",
    ],
)
def test_a_summary_of_a_project_still_searches(message):
    assert not _RECAP.search(message)
