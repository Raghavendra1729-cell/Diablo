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
_EMPHASIS = re.compile(r"`|\*\*|__")
_LINE_MARK = re.compile(r"^(?:\*+|#+) ", re.MULTILINE)


def speakable(piece: str) -> str:
    return _LINE_MARK.sub("", _EMPHASIS.sub("", piece))


def strip_voice_markdown(text: str) -> str:
    return speakable(_LINK.sub(r"\1", text)).strip()
