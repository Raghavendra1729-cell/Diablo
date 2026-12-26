import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from prometheus_client import Counter

from src.config import settings
from src.llm.schemas import (
    BookMeetingArguments,
    CheckAvailabilityArguments,
    GetCpProfilesArguments,
    GetRepoActivityArguments,
    ListMyReposArguments,
    ReadFileArguments,
    StrictModel,
    ToolCallSchema,
)
from src.retrieval import code_reader
from src.tools.base import ToolResult
from src.tools.calendar_tools import book_slot, check_availability_from, format_voice_slots, spoken_day
from src.tools.cp_tools import get_cp_profiles
from src.tools.github_tools import get_repo_activity, list_my_repos

logger = logging.getLogger(__name__)
# Tools that read live data from outside; their results beat older numbers in the context.
LIVE_TOOLS = ("get_cp_profiles", "list_my_repos", "get_repo_activity")
TOOL_CALLS = Counter("diablo_tool_calls", "Tool calls by tool and result", ["tool", "result"])


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: type[StrictModel]
    run: Callable[..., Awaitable[ToolResult]]
    needs_booking: bool = False
    changes_state: bool = False
    channels: tuple[str, ...] = ("web", "voice")
    result_text: Callable[[ToolResult, dict, str], str] = lambda result, arguments, channel: result.message


# A list of twenty times in the reply only repeats the buttons, and it took the model seconds to write.
_SHOWN_AS_BUTTONS = (
    "The page shows these times as buttons under your reply. Answer the question they just asked and do not repeat an "
    "earlier reply. Use one or two short sentences, call the day {day}, and do not list the times."
)


def _availability_text(result: ToolResult, arguments: dict, channel: str) -> str:
    if not result.success:
        return f"[AVAILABILITY ERROR]: {result.message}"
    day, slots = result.data["date"], result.data["slots"]
    if channel == "voice":
        listed = format_voice_slots(slots)
    else:
        listed = ", ".join(slots) if slots else "None available"
    full = (
        ""
        if day == arguments["date"]
        else f"No free slots on {arguments['date']}. The next day with free slots is {day}.\n"
    )
    text = f"{full}[AVAILABILITY RESULTS for {day}]:\n{listed}"
    if slots and channel == "web":
        text += "\n" + _SHOWN_AS_BUTTONS.format(day=spoken_day(day))
    return text


async def _read_file(repo: str, path: str, start_line: int) -> ToolResult:
    read = await code_reader.read_file(repo, path, start_line)
    return ToolResult(success=read.chunk is not None, data={"chunk": read.chunk}, message=read.as_text())


# One row per tool: add a row here and a call model in src/llm/schemas.py to offer another tool.
TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool(
            "read_file",
            "Reads up to 120 lines of one file from one of his repositories, at the commit that is indexed. "
            "Use it when the question needs code detail that the context does not show. "
            "The file must be one named in a file card.",
            ReadFileArguments,
            _read_file,
            channels=("web",),
        ),
        Tool(
            "get_cp_profiles",
            "Reads his live ratings, contest counts, problems solved and latest submissions from the competitive "
            "programming sites he uses. Use it for any question about those.",
            GetCpProfilesArguments,
            get_cp_profiles,
        ),
        Tool(
            "list_my_repos",
            "Lists his most recently pushed public repositories on GitHub, with the total count. "
            "Use it for what he is building or working on now.",
            ListMyReposArguments,
            list_my_repos,
        ),
        Tool(
            "get_repo_activity",
            "Reads the latest commits, languages and stars of one of his public repositories.",
            GetRepoActivityArguments,
            get_repo_activity,
        ),
        Tool(
            "check_availability",
            "Lists the free meeting slots on one day, or on the next day that has any. Call it before you offer times.",
            CheckAvailabilityArguments,
            check_availability_from,
            needs_booking=True,
            result_text=_availability_text,
        ),
        Tool(
            "book_meeting",
            "Books the meeting. Call it only after the visitor has confirmed the details.",
            BookMeetingArguments,
            book_slot,
            needs_booking=True,
            changes_state=True,
        ),
    )
}


def available_tools(channel: str) -> list[Tool]:
    return [t for t in TOOLS.values() if channel in t.channels and (not t.needs_booking or settings.booking_enabled)]


async def execute_tool(call: ToolCallSchema) -> ToolResult:
    arguments: dict[str, Any] = call.arguments.model_dump()
    logger.info("running tool %s with arguments %s", call.name, sorted(arguments))
    try:
        result = await TOOLS[call.name].run(**arguments)
    except Exception:
        logger.exception("tool %s failed", call.name)
        result = ToolResult(success=False, error="execution_error", message=f"The {call.name} tool failed.")
    TOOL_CALLS.labels(call.name, "ok" if result.success else "error").inc()
    return result
