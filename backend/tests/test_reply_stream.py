import pytest

from src.llm.reply_stream import ReplyStream


def run(deltas: list[str]) -> tuple[str, ReplyStream]:
    gate = ReplyStream()
    sent = "".join(gate.feed(d) for d in deltas) + gate.finish()
    return sent, gate


def splits(text: str):
    for i in range(1, len(text)):
        yield [text[:i], text[i:]]
    yield list(text)


@pytest.mark.parametrize("deltas", splits("He built a server.\nIt uses threads."))
def test_prose_passes_through_unchanged(deltas):
    sent, gate = run(deltas)
    assert sent == "He built a server.\nIt uses threads."
    assert gate.text == sent and gate.tool_text == ""


@pytest.mark.parametrize("deltas", splits('Let me look.\nTOOL: {"name": "x"}'))
def test_a_tool_line_is_never_streamed(deltas):
    sent, gate = run(deltas)
    assert sent == "Let me look."
    assert gate.text == "Let me look."
    assert gate.tool_text == 'TOOL: {"name": "x"}'


def test_a_reply_that_is_only_a_tool_call_streams_nothing():
    sent, gate = run(['TOOL: {"name"', ': "x"}', "\nthanks"])
    assert sent == "" and gate.text == ""
    assert gate.tool_text == 'TOOL: {"name": "x"}\nthanks'


def test_text_after_the_tool_line_start_is_part_of_the_tool_call():
    _, gate = run(["TOOL:\n", '{"name": "x"}'])
    assert gate.tool_text == 'TOOL:\n{"name": "x"}'


@pytest.mark.parametrize("deltas", splits("<think>plan the answer</think>He built it."))
def test_a_leading_think_block_is_dropped(deltas):
    sent, gate = run(deltas)
    assert sent == "He built it."
    assert gate.text == "He built it."


def test_an_unfinished_think_block_streams_nothing():
    sent, _ = run(["<think>never ends"])
    assert sent == ""


def test_a_line_that_starts_like_a_tool_but_is_not_one_is_released_at_the_end():
    sent, gate = run(["TOO"])
    assert sent == "TOO" and gate.text == "TOO"


def test_a_line_starting_with_the_letter_t_is_released_as_soon_as_it_cannot_be_a_tool():
    gate = ReplyStream()
    assert gate.feed("T") == ""
    assert gate.feed("h") == "Th"


def test_tool_in_the_middle_of_a_line_is_prose():
    sent, gate = run(["Use the TOOL: button."])
    assert sent == "Use the TOOL: button."
    assert gate.tool_text == ""


@pytest.mark.parametrize("deltas", splits('Let me check. TOOL: {"name": "x"}'))
def test_a_tool_call_in_the_middle_of_a_line_is_held_and_the_prose_before_it_stays(deltas):
    sent, gate = run(deltas)
    assert sent == "Let me check."
    assert gate.tool_text == 'TOOL: {"name": "x"}'


@pytest.mark.parametrize("deltas", splits('Let me check.\n```json\nTOOL: {"name": "x"}\n```'))
def test_a_tool_call_inside_a_fence_is_held_with_its_opening_fence(deltas):
    sent, gate = run(deltas)
    assert sent == "Let me check."
    assert gate.tool_text.startswith('TOOL: {"name": "x"}')


@pytest.mark.parametrize("deltas", splits("<think>plan</think>\n\nHe built it.  \n"))
def test_streamed_text_has_no_leading_or_trailing_blank_space(deltas):
    sent, gate = run(deltas)
    assert sent == "He built it." and gate.text == sent
