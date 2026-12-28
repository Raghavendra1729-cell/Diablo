import datetime
import hashlib
import re
import time
from collections import OrderedDict

from src.config import settings
from src.llm.schemas import BookMeetingCall
from src.schemas import BookingUI, ChatResponse
from src.tools.base import ToolResult
from src.tools.calendar_tools import (
    BOOKING_WINDOW_DAYS,
    check_availability,
    day_can_be_booked,
    spoken_day,
    today_ist,
)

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
# "How does HostelHub let a student book a slot?" asks about an app. "How do I book a slot?" does not.
_ABOUT_AN_APP = re.compile(
    r"\W*(?:how|which|what|where|why|does|did|is|explain|describe|tell\s+me)\b"
    r"(?!.*\b(?:i|we|us|with\s+(?:him|you)|(?:his|your)\s+(?:availability|calendar))\b)",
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
# "4 pm", "4:30pm", "16:00", "09:30". A bare "4" or "4:30" could be morning or afternoon, so it does not count.
_CLOCK = r"(?:\b(?:1[0-2]|0?[1-9])(?::[0-5]\d)?\s*[ap]\.?m\b\.?" r"|\b(?:0\d|1[3-9]|2[0-3]):[0-5]\d\b(?!\s*[ap]\.?m\b))"
_CLOCK_TIME = re.compile(_CLOCK, re.IGNORECASE)
# The slots are in IST, so a time in another zone is not looked up as if it were.
_OTHER_ZONE = re.compile(r"\b(?:utc|gmt|bst|cet|cest|[ecmp][sd]?t|sgt|my\s+time)\b", re.IGNORECASE)
# The whole message again: "Is 4 pm free?", "what about 16:00?", "is he available at 4:30pm".
_TIME_QUESTION = re.compile(
    r"\s*(?:(?:and|ok|okay|so)\b[\s,]*)?"
    r"(?:(?:is|are|would)\s+(?:he|you|linga)\s+(?:be\s+)?(?:free|available)|(?:can|could)\s+(?:he|you|we|i)\s+do"
    r"|(?:what|how)\s+about|is|does|would)?\s*(?:at\s+)?"
    rf"{_CLOCK}(?:\s*ist\b)?\s*(?:(?:free|available|open|ok|okay|possible|work)\b)?[\s.?!]*",
    re.IGNORECASE,
)
# A bare "4 pm" may be the answer to "what time suits you?", so it is not taken as a question.
_ASKS = re.compile(
    r"\?|\b(?:is|are|would|does|can|could|about|free|available|open|possible|work|book)\b", re.IGNORECASE
)
_DAY_QUESTION = re.compile(
    r"\s*(?:(?:and|ok|okay|so)\b[\s,]*)?(?:is|are|would)\s+(?:he|you|linga)\s+(?:be\s+)?(?:free|available)[\s.?!]*",
    re.IGNORECASE,
)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
    r"|nov(?:ember)?|dec(?:ember)?)"
)
_WEEKDAY = rf"(?:{'|'.join(_WEEKDAYS)})"
_DAY = re.compile(
    rf"\b(?:(?:on|for)\s+)?(?:(?P<near>today|tomorrow)|(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})"
    rf"|(?:(?P<weekday>{_WEEKDAY}),?\s+)?(?:the\s+)?(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m1>{_MONTH})"
    rf"|(?P<m2>{_MONTH})\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?)(?:,?\s+(?P<year>20\d{{2}}))?|(?P<alone>{_WEEKDAY}))\b",
    re.IGNORECASE,
)
# What a reply looks like when it says a time is free: the server's own sentences, and a clock time that "is free".
_FREE_CLAIM = re.compile(
    r"\bhas (?:no )?free times\b|\bPick (?:it|one|a time) below\b"
    rf"|{_CLOCK}(?:(?<!\.)|(?<=\.m\.))[^.?!\n]{{0,60}}\bis (?:not )?free\b"
    rf"|\bis (?:not )?(?:free|available) (?:at |from )?{_CLOCK}",
    re.IGNORECASE,
)
NOT_CHECKED_REPLY = "I have not checked the calendar for that. Pick a day below to see the times that are free."
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
ASKED_TTL_S = 900
MAX_SHORT_MESSAGE = 120
MAX_ASKED = 1000

# When each confirmation was asked for, the oldest first, under a hash of who was asked and what.
_asked: OrderedDict[str, float] = OrderedDict()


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


def _key(call: BookMeetingCall, visitor_id: str) -> str:
    a = call.arguments
    return hashlib.sha256(repr((visitor_id, a.date, a.time, a.email.lower(), a.name)).encode()).hexdigest()


def _drop_old() -> None:
    oldest_kept = time.monotonic() - ASKED_TTL_S
    while _asked and next(iter(_asked.values())) <= oldest_kept:
        _asked.popitem(last=False)


def ask_to_confirm(call: BookMeetingCall, visitor_id: str) -> str:
    """The server remembers what it asked, because the history a client sends back can say anything."""
    _drop_old()
    key = _key(call, visitor_id)
    _asked[key] = time.monotonic()
    _asked.move_to_end(key)
    while len(_asked) > MAX_ASKED:
        _asked.popitem(last=False)
    return confirmation_message(call)


def cannot_book(call: BookMeetingCall, channel: str) -> ChatResponse | None:
    """The reply for a day that is past, too far ahead or not in the calendar at all, so that nobody is asked to
    confirm it. None when the day is fine."""
    if day_can_be_booked(call.arguments.date):
        return None
    pick = "Pick a day below," if channel == "web" else "Pick a day"
    return ChatResponse(
        response=f"I cannot book {_named_day(call.arguments.date)}. {pick} from today up to {BOOKING_WINDOW_DAYS} days ahead.",
        ui={"type": "calendar"} if channel == "web" else None,
    )


def was_asked(call: BookMeetingCall, previous_reply: str | None, visitor_id: str) -> bool:
    _drop_old()
    return (
        _key(call, visitor_id) in _asked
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
        and not _ABOUT_AN_APP.match(user_message)
        and not bool(_ISO_DATE.search(user_message))
    )


def _short_text(user_message: str) -> str | None:
    """The message with runs of spaces collapsed, or None if it is long. The patterns have many optional parts, and
    a message padded with spaces kept one busy for seconds."""
    text = " ".join(user_message.replace("\u2019", "'").split())
    return text if len(text) <= MAX_SHORT_MESSAGE else None


def _to_date(match: re.Match[str], today: datetime.date) -> datetime.date | None:
    """The day a _DAY match means, or None when it is not certain."""
    if near := match["near"]:
        return today + datetime.timedelta(days=near.lower() == "tomorrow")
    if alone := match["alone"]:
        # "Monday" said on a Monday can mean today or next week.
        ahead = (_WEEKDAYS.index(alone.lower()) - today.weekday()) % 7
        return today + datetime.timedelta(days=ahead) if ahead else None
    try:
        if iso := match["iso"]:
            return datetime.date.fromisoformat(iso)
        month = _MONTHS.index((match["m1"] or match["m2"])[:3].lower()) + 1
        day = datetime.date(int(match["year"] or today.year), month, int(match["d1"] or match["d2"]))
        # In late December "3 January" is next year, but "3 October" is a day that has passed.
        if not match["year"] and day < today:
            next_year = day.replace(year=day.year + 1)
            day = next_year if (next_year - today).days <= BOOKING_WINDOW_DAYS else day
    except ValueError:
        return None
    weekday = match["weekday"]
    return None if weekday and _WEEKDAYS[day.weekday()] != weekday.lower() else day


def _day_talked_about(replies: list[str], today: datetime.date) -> datetime.date | None:
    """The bookable day the latest reply named as "Sunday 27 December". It only chooses which day to look up."""
    for reply in reversed(replies):
        for match in reversed(list(_DAY.finditer(reply))):
            day = _to_date(match, today) if match["weekday"] else None
            if day and 0 <= (day - today).days <= BOOKING_WINDOW_DAYS:
                return day
    return None


def day_to_check(user_message: str, replies: list[str], today: datetime.date) -> datetime.date | None:
    """The day to look up when the message is only a wish to book or a question whether a time or a day is free.
    None when it asks for more, or names a day or a time that is not clear: the model answers those."""
    text = _short_text(user_message)
    if text is None or not _ASKS.search(text):
        return None
    named = list(_DAY.finditer(text))
    day = _to_date(named[0], today) if len(named) == 1 else None
    if named and day is None:
        return None
    rest = " ".join(_DAY.sub(" ", text).split())
    patterns = (_PLAIN_WISH, _TIME_QUESTION, *([_DAY_QUESTION] if day else []))
    if not any(p.fullmatch(rest) for p in patterns):
        return None
    return day or _day_talked_about(replies, today) or today


def claims_a_free_time(reply: str) -> bool:
    return bool(_FREE_CLAIM.search(reply))


def pick_a_time(asked_day: str, free_day: str) -> str:
    if free_day == asked_day:
        return f"{spoken_day(free_day)} has free times. Pick one below."
    return f"{spoken_day(asked_day)} has no free times. The next free day is {spoken_day(free_day)}. Pick a time below."


def _minutes(slot: str) -> int:
    return int(slot[:2]) * 60 + int(slot[3:])


def _clock_time(user_message: str) -> str | None:
    """The one clear clock time in the message as HH:MM, or None."""
    found = _CLOCK_TIME.findall(user_message)
    if len(found) != 1 or _OTHER_ZONE.search(user_message):
        return None
    text = re.sub(r"[\s.]", "", found[0]).upper()
    if text[-1] != "M":
        return text
    return datetime.datetime.strptime(text, "%I:%M%p" if ":" in text else "%I%p").strftime("%H:%M")


def time_fact(user_message: str, day: str, slots: list[str]) -> str | None:
    """Whether the time the visitor named is free, worked out here so that the model does not have to."""
    wanted = _clock_time(user_message)
    if wanted is None or not slots:
        return None
    spoken = datetime.datetime.strptime(wanted, "%H:%M").strftime("%-I:%M %p").replace(":00", "").lower()
    named = f"{wanted} ({spoken}) IST on {spoken_day(day)}"
    if wanted in slots:
        return f"{named} is free."
    closest = sorted(sorted(slots, key=lambda s: abs(_minutes(s) - _minutes(wanted)))[:2])
    return (
        f"{named} is not free. The closest free time{'s are' if len(closest) > 1 else ' is'} {' and '.join(closest)}."
    )


def availability_reply(user_message: str, asked_day: str, result: ToolResult) -> ChatResponse:
    """The answer to a message that day_to_check took, written from the calendar's result."""
    asked = spoken_day(asked_day)
    if not result.success or not result.data["slots"]:
        if result.success:
            text = f"{asked} has no free times. Pick another day below."
        elif result.error == "date_out_of_window":
            text = f"I cannot book {asked}. Pick a day below, from today up to {BOOKING_WINDOW_DAYS} days ahead."
        else:
            text = "I could not check the calendar just now, so I cannot say which times are free. Try a day below in a minute."
        return ChatResponse(response=text, ui={"type": "calendar"})
    free_day, slots = result.data["date"], result.data["slots"]
    text = _slots_reply(user_message, asked_day, free_day, slots)
    return ChatResponse(response=text, ui=BookingUI(type="booking", date=free_day, slots=slots))


def _slots_reply(user_message: str, asked_day: str, free_day: str, slots: list[str]) -> str:
    fact = time_fact(user_message, free_day, slots)
    if fact is None:
        return pick_a_time(asked_day, free_day)
    free = fact.endswith("is free.")
    if free_day == asked_day:
        start = "Yes, " if free else "No, "
    else:
        start = f"{spoken_day(asked_day)} has no free times, {'but' if free else 'and'} "
    return f"{start}{fact}{' Pick it below to book.' if free else ''}"


def _named_day(iso_day: str) -> str:
    """The weekday next to the date, so that a visitor who said "Friday" sees a wrong day before saying yes."""
    try:
        return f"{spoken_day(iso_day)} ({iso_day})"
    except ValueError:
        return iso_day


def confirmation_message(call: BookMeetingCall) -> str:
    args = call.arguments
    return (
        "Please confirm these interview details before I book them: "
        f"{_named_day(args.date)} at {args.time} IST for {args.name} ({args.email}). Is that correct?"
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
