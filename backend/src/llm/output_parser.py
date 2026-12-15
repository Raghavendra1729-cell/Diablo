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


def _speak(text: str, line_start: bool) -> str:
    text = _EMPHASIS.sub("", _LINK.sub(r"\1", text))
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
