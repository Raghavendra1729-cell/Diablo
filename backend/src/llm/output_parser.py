import json
import logging
import re

from pydantic import TypeAdapter

from src.llm.reply_stream import TOOL_PREFIX
from src.llm.schemas import ToolCallSchema

logger = logging.getLogger(__name__)

_TOOL_CALL = TypeAdapter(ToolCallSchema)
_FENCE = re.compile(r"^```(?:json)?\s*")


def parse_tool_call(tool_text: str) -> ToolCallSchema | None:
    """The JSON object after TOOL:, or None. Code fences and anything after the object are ignored."""
    body = _FENCE.sub("", tool_text.strip().removeprefix(TOOL_PREFIX).strip())
    try:
        obj, _ = json.JSONDecoder().raw_decode(body[body.index("{") :])
        return _TOOL_CALL.validate_python(obj)
    except ValueError as e:
        logger.warning("rejected a tool call (%s)", type(e).__name__)
        return None


_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_LINK_OPEN = re.compile(r"\[[^\]]*(?:\](?:\([^)]*)?)?$")
_EMPHASIS = re.compile(r"`|\*\*|__")
_LINE_MARK = re.compile(r"(?<=\n)(?:\*+|#+) ")
_FIRST_LINE_MARK = re.compile(r"(?:\A|(?<=\n))(?:\*+|#+) ")
_MARKER_TAIL = re.compile(r"[*_#]+$")
# Bare web addresses, citation marks like [1] and code fences are never read aloud.
_UNSPOKEN = re.compile(r"(?:https?://|www\.)\S+|\[\d+\]|```\w*")
# The end of a piece that could still grow into one of those, held back until it is known.
_UNSPOKEN_TAIL = re.compile(
    r"(?:(?<!\]\()(?:https?://|www\.)\S*|\bh(?:t(?:t(?:p(?:s)?)?)?)?|\bw(?:w(?:w)?)?|\[\d*|`{1,3}\w*)$"
)


def _speak(text: str, line_start: bool) -> str:
    text = re.sub(r"(?<=\S) {2,}(?=\S)", " ", _EMPHASIS.sub("", _UNSPOKEN.sub("", _LINK.sub(r"\1", text))))
    return (_FIRST_LINE_MARK if line_start else _LINE_MARK).sub("", text)


def strip_voice_markdown(text: str) -> str:
    return _speak(text, True).strip()


class VoiceMarkdownStripper:
    """Turns streamed markdown into speakable text, holding back what could still become a marker or link."""

    def __init__(self) -> None:
        self._held = ""
        self._line_start = True

    def feed(self, piece: str) -> str:
        text = self._held + piece
        link = _LINK_OPEN.search(text)
        cut = link.start() if link else len(text)
        tail = _MARKER_TAIL.search(text, 0, cut)
        if tail:
            cut = tail.start()
        unspoken = _UNSPOKEN_TAIL.search(text, 0, cut)
        if unspoken:
            cut = unspoken.start()
        self._held = text[cut:]
        return self._emit(text[:cut])

    def finish(self) -> str:
        text, self._held = self._held, ""
        return self._emit(text)

    def _emit(self, text: str) -> str:
        if not text:
            return ""
        out = _speak(text, self._line_start)
        self._line_start = text.endswith("\n")
        return out
