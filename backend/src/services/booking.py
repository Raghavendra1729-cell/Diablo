import datetime
import re
import time
from collections import OrderedDict

from src.config import settings
from src.llm.schemas import BookMeetingCall
from src.schemas import BookingUI, ChatResponse
from src.tools.base import ToolResult
from src.tools.calendar_tools import check_availability, spoken_day, today_ist

_YES = (
    r"yes|yeah|yep|yup|sure|ok(?:ay)?|please(?:\s+do)?|do\s+it|book\s+it|go\s+ahead|confirm(?:ed)?"
    r"|sounds\s+good|looks\s+good|perfect|correct|right|that(?:['\u2019]s|\s+is)\s+(?:right|correct)"
)
_CONFIRMATION = re.compile(rf"\s*(?:{_YES})(?:[\s,.!]+(?:{_YES}))*[\s,.!]*", re.IGNORECASE)
# A wish to meet, not any mention of the words: "how does he prepare for interviews" is a normal question.
_BOOKING_INTENT = re.compile(
    r"\b(?:book|schedule|arrange|set\s+up)\b.*\b(?:call|meeting|interview|slot|time|chat)\b"
    r"|\b(?:his|your)\s+(?:availability|calendar)\b|\b(?:call|meeting|interview)\s+(?:slots?|availability)\b",
    re.IGNORECASE,
)
# The whole message, so that a time, a day or a second question in it still reaches the model.
_PLAIN_WISH = re.compile(
    r"\s*(?:(?:hi|hello|hey)\b[\s,.!]*)?"
    r"(?:(?:i'd|i\s+would)\s+like\s+to|i\s+want\s+to|(?:can|could|may)\s+(?:i|we|you)|how\s+(?:do|can)\s+i|please|let's)?\s*"
    r"(?:book|schedule|arrange|set\s+up)\s+(?:an?\s+)?(?:(?:quick|short)\s+)?(?:call|meeting|interview|chat)"
    r"(?:\s+with\s+(?:him|you|linga|raghavendra|linga\s+raghavendra))?(?:\s+please)?[\s.?!]*",
    re.IGNORECASE,
)
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
ASKED_TTL_S = 900
MAX_ASKED = 1000

_asked: OrderedDict[tuple, float] = OrderedDict()


def format_voice_booking_msg(date: str, time_str: str, email: str, name: str) -> str:
    try:
        dt = datetime.datetime.strptime(date, "%Y-%m-%d")
        nice_date = "today" if dt.date() == today_ist() else dt.strftime("%A, %B %-d")
        nice_time = datetime.datetime.strptime(time_str, "%H:%M").strftime("%-I:%M %p")
        return (
            f"Booked! {nice_date} at {nice_time}. "
            f"Confirmation sent to {email}. "
            f"I look forward to speaking with you, {name}!"
        )
    except ValueError:
        return f"Booked! Confirmation sent to {email}. Looking forward to it!"


def is_explicit_confirmation(user_message: str) -> bool:
    return bool(_CONFIRMATION.fullmatch(user_message))


def _key(call: BookMeetingCall, visitor_id: str) -> tuple:
    a = call.arguments
    return (visitor_id, a.date, a.time, a.email.lower(), a.name)


def ask_to_confirm(call: BookMeetingCall, visitor_id: str) -> str:
    """The server remembers what it asked, because the history a client sends back can say anything."""
    key = _key(call, visitor_id)
    _asked[key] = time.monotonic()
    _asked.move_to_end(key)
    while len(_asked) > MAX_ASKED:
        _asked.popitem(last=False)
    return confirmation_message(call)


def was_asked(call: BookMeetingCall, previous_reply: str | None, visitor_id: str) -> bool:
    asked_at = _asked.get(_key(call, visitor_id))
    return (
        asked_at is not None
        and time.monotonic() - asked_at < ASKED_TTL_S
        and previous_reply is not None
        and previous_reply.strip().endswith(confirmation_message(call))
    )


def forget(call: BookMeetingCall, visitor_id: str) -> None:
    _asked.pop(_key(call, visitor_id), None)


def needs_calendar_ui(user_message: str, channel: str) -> bool:
    return (
        settings.booking_enabled
        and channel == "web"
        and bool(_BOOKING_INTENT.search(user_message))
        and not bool(_ISO_DATE.search(user_message))
    )


def is_plain_wish(user_message: str) -> bool:
    """ "I'd like to book a call": nothing to answer but the free day."""
    return bool(_PLAIN_WISH.fullmatch(user_message.replace("\u2019", "'")))


def pick_a_time(asked_day: str, free_day: str) -> str:
    if free_day == asked_day:
        return f"{spoken_day(free_day)} has free times. Pick one below."
    return f"{spoken_day(asked_day)} has no free times. The next free day is {spoken_day(free_day)}. Pick a time below."


def confirmation_message(call: BookMeetingCall) -> str:
    args = call.arguments
    return (
        "Please confirm these interview details before I book them: "
        f"{args.date} at {args.time} IST for {args.name} ({args.email}). Is that correct?"
    )


async def slot_unavailable(date: str, channel: str) -> ChatResponse:
    avail = await check_availability(date=date)
    if avail.success and avail.data and avail.data.get("slots"):
        slots_text = ", ".join(avail.data["slots"])
        return ChatResponse(
            response=f"That slot isn't available. Open slots on {date}: {slots_text}. Which works for you?",
            ui=BookingUI(type="booking", date=date, slots=avail.data["slots"]) if channel == "web" else None,
        )
    return ChatResponse(response="That slot is no longer available. Please try another date or time.")


async def finish_booking(call: BookMeetingCall, result: ToolResult, channel: str) -> ChatResponse:
    args = call.arguments
    if result.success:
        message = result.message
        if channel == "voice":
            message = format_voice_booking_msg(args.date, args.time, result.data["email"], args.name)
        return ChatResponse(response=message, booking_confirmed=True, booking_details=result.data)
    if result.error == "slot_unavailable":
        return await slot_unavailable(args.date, channel)
    return ChatResponse(response=result.message)
